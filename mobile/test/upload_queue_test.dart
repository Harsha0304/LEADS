import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:cs_leads/upload_queue.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late Directory dir;
  late int now;
  late int me;

  File audio(String name) => File('${dir.path}/$name')..writeAsBytesSync([1, 2, 3]);
  PendingUpload rec(File f, {int user = 0}) => PendingUpload(f.path, 12, 'audio/mp4', '2026-12-10T10:00:00Z', 60, true, 'app', userId: user);

  void hooks() {
    UploadQueue.clock = () => now;
    UploadQueue.currentUser = () => me;
  }

  /// Puts recordings on "disk" the way an earlier run of the app would have left them.
  void preload(List<Map<String, dynamic>> saved) {
    SharedPreferences.setMockInitialValues({'upload_queue': jsonEncode(saved)});
    UploadQueue.resetForTests();
    hooks();
  }

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    UploadQueue.resetForTests();
    dir = Directory.systemTemp.createTempSync('queue');
    now = 1000000;
    me = 7;
    hooks();
  });
  tearDown(() => dir.deleteSync(recursive: true));

  test('retries start at 15 seconds, slow down, and settle at every 15 minutes', () {
    expect(UploadQueue.backoff(0), const Duration(seconds: 15));
    expect(UploadQueue.backoff(1), const Duration(seconds: 15));
    expect(UploadQueue.backoff(2), const Duration(seconds: 30));
    expect(UploadQueue.backoff(5), const Duration(minutes: 5));
    expect(UploadQueue.backoff(7), const Duration(minutes: 15));
    expect(UploadQueue.backoff(500), const Duration(minutes: 15));
  });

  test('a recording is uploaded and only then removed from the phone', () async {
    final f = audio('a.m4a');
    final tried = <String>[];
    UploadQueue.uploader = (u, file) async => tried.add(u.id);
    await UploadQueue.add(rec(f));
    expect(await UploadQueue.flush(), 0);
    expect(tried, hasLength(1));
    expect(f.existsSync(), isFalse);
    expect(UploadQueue.status.value.waiting, 0);
    expect((await SharedPreferences.getInstance()).getString('upload_queue'), '[]');
  });

  test('a failed upload stays on the phone, says why, and is retried by itself once it is due', () async {
    final f = audio('b.m4a');
    final ids = <String>[];
    UploadQueue.uploader = (u, file) async {
      ids.add(u.id);
      if (ids.length == 1) throw UploadFailure('Storage is not connected yet.');
    };
    await UploadQueue.add(rec(f));
    expect(await UploadQueue.flush(), 1);
    expect(f.existsSync(), isTrue);
    expect(UploadQueue.status.value.waiting, 1);
    expect(UploadQueue.status.value.lastError, 'Storage is not connected yet.');

    now += 5000; // not due yet: the timer does nothing
    expect(await UploadQueue.flush(), 1);
    expect(ids, hasLength(1));

    now += 20000; // 25 s after the failure: due, the timer tries again
    expect(await UploadQueue.flush(), 0);
    expect(ids, hasLength(2));
    expect(ids.toSet(), hasLength(1), reason: 'every try carries the same id so the server never makes duplicates');
    expect(f.existsSync(), isFalse);
    expect(UploadQueue.status.value.lastError, '');
  });

  test('Retry now does not wait for the timer', () async {
    final f = audio('c.m4a');
    var calls = 0;
    UploadQueue.uploader = (u, file) async {
      if (++calls == 1) throw UploadFailure('No internet.');
    };
    await UploadQueue.add(rec(f));
    expect(await UploadQueue.flush(), 1);
    expect(await UploadQueue.flush(force: true), 0);
    expect(calls, 2);
  });

  test('a recording that arrives while another one is uploading is not lost', () async {
    final a = audio('a.m4a'), b = audio('b.m4a');
    final gate = Completer<void>();
    final done = <String>[];
    UploadQueue.uploader = (u, file) async {
      if (file.path == a.path) await gate.future;
      done.add(file.path);
    };
    await UploadQueue.add(rec(a));
    await Future<void>.delayed(Duration.zero); // the first upload is now in flight
    await UploadQueue.add(rec(b));
    gate.complete();
    expect(await UploadQueue.flush(), 0);
    expect(done, [a.path, b.path]);
    expect(a.existsSync() || b.existsSync(), isFalse);
  });

  test('recordings queued by an older version of the app still upload', () async {
    final f = audio('old.m4a');
    preload([{'path': f.path, 'lead': 3, 'ct': 'audio/mp4', 'at': '2026-12-01T10:00:00Z', 'dur': 30, 'consent': true, 'src': 'app'}]);
    PendingUpload? seen;
    UploadQueue.uploader = (u, file) async => seen = u;
    expect(await UploadQueue.flush(), 0);
    expect(seen!.leadId, 3);
    expect(seen!.id, isNotEmpty);
    expect(seen!.userId, me);
    expect(f.existsSync(), isFalse);
  });

  test("another person's recordings are never uploaded under this login", () async {
    final f = audio('theirs.m4a');
    var called = false;
    UploadQueue.uploader = (u, file) async => called = true;
    await UploadQueue.add(rec(f, user: 99));
    expect(await UploadQueue.flush(force: true), 0); // nothing waiting for me
    expect(called, isFalse);
    expect(f.existsSync(), isTrue);
    me = 99; // they sign in again
    expect(await UploadQueue.flush(), 0);
    expect(called, isTrue);
  });

  test('nothing is touched while nobody is signed in', () async {
    final f = audio('x.m4a');
    var called = false;
    UploadQueue.uploader = (u, file) async => called = true;
    me = 0;
    await UploadQueue.add(rec(f));
    expect(await UploadQueue.flush(force: true), 1);
    expect(called, isFalse);
    expect(f.existsSync(), isTrue);
  });

  test('a problem that affects everything ends the round instead of failing each recording in turn', () async {
    final files = [for (var i = 0; i < 3; i++) audio('$i.m4a')];
    preload([for (final f in files) rec(f, user: me).toJson()]);
    var calls = 0;
    UploadQueue.uploader = (u, file) async {
      calls++;
      throw UploadFailure('No internet.', everywhere: true);
    };
    expect(await UploadQueue.flush(force: true), 3);
    expect(calls, 1);
    expect(files.every((f) => f.existsSync()), isTrue);
  });

  test('a problem with one recording does not hold up the others', () async {
    final files = [for (var i = 0; i < 3; i++) audio('$i.m4a')];
    preload([for (final f in files) rec(f, user: me).toJson()]);
    final uploaded = <String>[];
    UploadQueue.uploader = (u, file) async {
      if (file.path == files[0].path) throw UploadFailure('Unknown lead');
      uploaded.add(file.path);
    };
    expect(await UploadQueue.flush(force: true), 1);
    expect(uploaded, [files[1].path, files[2].path]);
    expect(files[0].existsSync(), isTrue);
  });

  test('a recording whose file has gone is dropped instead of retried forever', () async {
    final f = audio('gone.m4a');
    preload([rec(f, user: me).toJson()]);
    f.deleteSync();
    var called = false;
    UploadQueue.uploader = (u, file) async => called = true;
    expect(await UploadQueue.flush(), 0);
    expect(called, isFalse);
  });

  test('unexpected errors are kept as a message and retried too', () async {
    final f = audio('boom.m4a');
    UploadQueue.uploader = (u, file) async => throw const FormatException('weird');
    await UploadQueue.add(rec(f));
    expect(await UploadQueue.flush(), 1);
    expect(UploadQueue.status.value.lastError, contains('weird'));
    expect(f.existsSync(), isTrue);
  });
}

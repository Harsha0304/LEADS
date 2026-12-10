import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:dio/dio.dart';
import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';

/// Recordings are saved on the phone first, then uploaded straight to S3 with a presigned POST (the audio never
/// passes through our server). Nothing is deleted from the phone until storage has confirmed it.
///
/// If anything goes wrong (no signal, storage not connected yet, a timeout) the recording stays queued and the
/// app tries again by itself, slowly at first and then every 15 minutes, for as long as it takes. It also tries
/// the moment the app is opened or brought back to the front, and "Retry now" tries immediately.
class PendingUpload {
  PendingUpload(this.path, this.leadId, this.contentType, this.startedAt, this.durationSeconds, this.consent, this.source,
      {String? id, this.userId = 0, this.attempts = 0, this.nextTryAt = 0, this.lastError = ''})
      : id = id ?? newId();

  /// Sent on every try, so the server recognises a retry and never makes duplicate recordings.
  final String id;
  final String path;
  final int leadId;
  final String contentType;
  final String startedAt;
  final int durationSeconds;
  final bool consent;
  final String source; // app | manual
  int userId; // who recorded it; 0 = queued by an older version of the app
  int attempts;
  int nextTryAt; // epoch milliseconds; 0 = as soon as possible
  String lastError;

  Map<String, dynamic> toJson() => {
        'id': id, 'path': path, 'lead': leadId, 'ct': contentType, 'at': startedAt, 'dur': durationSeconds,
        'consent': consent, 'src': source, 'uid': userId, 'tries': attempts, 'next': nextTryAt, 'err': lastError,
      };

  static PendingUpload fromJson(Map<String, dynamic> j) => PendingUpload(
        j['path'], j['lead'], j['ct'], j['at'], j['dur'], j['consent'], j['src'],
        id: j['id'], userId: j['uid'] ?? 0, attempts: j['tries'] ?? 0, nextTryAt: j['next'] ?? 0, lastError: j['err'] ?? '');

  static String newId() {
    final r = Random.secure();
    final b = List<int>.generate(16, (_) => r.nextInt(256));
    b[6] = (b[6] & 0x0f) | 0x40; // version 4
    b[8] = (b[8] & 0x3f) | 0x80;
    String h(int from, int to) => b.sublist(from, to).map((x) => x.toRadixString(16).padLeft(2, '0')).join();
    return '${h(0, 4)}-${h(4, 6)}-${h(6, 8)}-${h(8, 10)}-${h(10, 16)}';
  }
}

/// A failed try. [everywhere] means the problem is not about this recording (no internet, storage down), so the rest
/// of the queue is left for the next round instead of failing the same way one by one.
class UploadFailure implements Exception {
  UploadFailure(this.message, {this.everywhere = false});
  final String message;
  final bool everywhere;
  @override
  String toString() => message;
}

/// What the screens show about uploads.
@immutable
class UploadStatus {
  const UploadStatus({this.waiting = 0, this.busy = false, this.lastError = ''});
  final int waiting; // recordings still on the phone
  final bool busy; // a try is running right now
  final String lastError; // why the last try failed, in plain words
  @override
  bool operator ==(Object other) => other is UploadStatus && other.waiting == waiting && other.busy == busy && other.lastError == lastError;
  @override
  int get hashCode => Object.hash(waiting, busy, lastError);
}

class UploadQueue {
  UploadQueue._();
  static const _key = 'upload_queue';
  static const checkEvery = Duration(seconds: 15);

  static final status = ValueNotifier<UploadStatus>(const UploadStatus());

  // Replaced in tests.
  static Future<void> Function(PendingUpload u, File f) uploader = _upload;
  static int Function() currentUser = () => Api.instance.signedIn ? Api.instance.userId : 0;
  static int Function() clock = () => DateTime.now().millisecondsSinceEpoch;

  static List<PendingUpload>? _items;
  static Future<List<PendingUpload>>? _loading;
  static Future<int>? _round;
  static bool _busy = false;
  static Timer? _timer;
  static bool _hooked = false;

  /// 15 s, 30 s, 1 min, 2 min, 5 min, 10 min, then every 15 minutes.
  static Duration backoff(int attempts) {
    const secs = [15, 30, 60, 120, 300, 600, 900];
    return Duration(seconds: secs[min(max(attempts, 1), secs.length) - 1]);
  }

  static Future<List<PendingUpload>> _load() => _loading ??= () async {
        final sp = await SharedPreferences.getInstance();
        try {
          _items = (jsonDecode(sp.getString(_key) ?? '[]') as List).map((e) => PendingUpload.fromJson(Map<String, dynamic>.from(e))).toList();
        } catch (_) {
          _items = [];
        }
        return _items!;
      }();

  static Future<void> _save() async {
    final sp = await SharedPreferences.getInstance();
    await sp.setString(_key, jsonEncode((_items ?? const <PendingUpload>[]).map((e) => e.toJson()).toList()));
    _publish();
  }

  static List<PendingUpload> _mine() {
    final me = currentUser();
    return (_items ?? const <PendingUpload>[]).where((u) => u.userId == 0 || u.userId == me).toList();
  }

  static void _publish() {
    final mine = _mine();
    final failed = mine.where((u) => u.lastError.isNotEmpty);
    status.value = UploadStatus(waiting: mine.length, busy: _busy, lastError: failed.isEmpty ? '' : failed.first.lastError);
  }

  static Future<int> pendingCount() async => (await _load()).length;

  /// Saves the recording in the queue (instantly) and starts uploading it in the background.
  static Future<void> add(PendingUpload u) async {
    final items = await _load();
    if (u.userId == 0) u.userId = currentUser();
    items.add(u);
    await _save();
    unawaited(flush(force: true));
  }

  /// Starts the automatic retries. Safe to call again and again.
  static void start() {
    _timer ??= Timer.periodic(checkEvery, (_) => flush());
    if (!_hooked) {
      _hooked = true;
      WidgetsBinding.instance.addObserver(_OnResume());
    }
    unawaited(flush());
  }

  /// Tries the recordings that are due (all of them with [force]). Calls made while a round is running join it
  /// instead of starting a second one. Returns how many are still waiting.
  static Future<int> flush({bool force = false}) => _round ??= _run(force).whenComplete(() => _round = null);

  static Future<int> _run(bool force) async {
    final items = await _load();
    final me = currentUser();
    if (me == 0 || items.isEmpty) return _mine().length; // nobody is signed in: leave everything where it is
    _busy = true;
    try {
      var adopted = false;
      for (final u in items) {
        if (u.userId == 0) {
          u.userId = me; // saved by an older app version: it belongs to whoever is signed in now
          adopted = true;
        }
      }
      if (adopted) await _save();
      _publish();
      final tried = <String>{};
      while (true) {
        PendingUpload? next;
        for (final u in items) {
          if (u.userId == me && !tried.contains(u.id) && (force || u.nextTryAt <= clock())) {
            next = u;
            break;
          }
        }
        if (next == null) break;
        final u = next;
        tried.add(u.id);
        final f = File(u.path);
        if (!await f.exists()) {
          items.remove(u); // the file is gone, nothing is left to upload
          await _save();
          continue;
        }
        try {
          await uploader(u, f);
          items.remove(u);
          try {
            await f.delete(); // only now, with storage's confirmation
          } catch (_) {}
          await _save();
        } on UploadFailure catch (e) {
          _failed(u, e.message);
          await _save();
          if (e.everywhere) break;
        } catch (e) {
          _failed(u, '$e');
          await _save();
        }
      }
    } finally {
      _busy = false;
      _publish();
    }
    return _mine().length;
  }

  static void _failed(PendingUpload u, String why) {
    u.attempts++;
    u.lastError = why;
    u.nextTryAt = clock() + backoff(u.attempts).inMilliseconds;
  }

  @visibleForTesting
  static void resetForTests() {
    _timer?.cancel();
    _timer = null;
    _items = null;
    _loading = null;
    _round = null;
    _busy = false;
    uploader = _upload;
    currentUser = () => Api.instance.signedIn ? Api.instance.userId : 0;
    clock = () => DateTime.now().millisecondsSinceEpoch;
    status.value = const UploadStatus();
  }

  // ─── the real upload: our server hands out a one-time S3 form, the phone posts the file to S3, the server confirms ───
  static final _s3 = Dio(BaseOptions(
    connectTimeout: const Duration(seconds: 20),
    sendTimeout: const Duration(minutes: 3),
    receiveTimeout: const Duration(seconds: 60),
    validateStatus: (_) => true,
  ));

  static Future<void> _upload(PendingUpload u, File f) async {
    final Map init;
    try {
      init = await Api.instance.post('/recordings/init/', {
        'id': u.id,
        'lead': u.leadId,
        'content_type': u.contentType,
        'started_at': u.startedAt,
        'duration_seconds': u.durationSeconds,
        'consent_announced': u.consent,
        'source': u.source,
      }) as Map;
    } on ApiError catch (e) {
      throw UploadFailure(e.message, everywhere: _notAboutThisFile(e.status));
    }
    if (init['uploaded'] == true) return; // an earlier try already got it into storage
    final post = Map<String, dynamic>.from(init['upload'] as Map);
    final fields = Map<String, dynamic>.from(post['fields'] as Map);
    final Response res;
    try {
      // S3 needs the file to be the last part of the form.
      res = await _s3.post('${post['url']}', data: FormData.fromMap({...fields, 'file': await MultipartFile.fromFile(f.path)}));
    } on DioException {
      throw UploadFailure('Could not reach storage. Check the internet connection.', everywhere: true);
    }
    final code = res.statusCode ?? 0;
    if (code < 200 || code >= 300) {
      final said = RegExp(r'<Code>(.*?)</Code>').firstMatch('${res.data}')?.group(1) ?? '$code';
      throw UploadFailure('Storage refused the upload ($said). An admin may need to check the storage settings.');
    }
    try {
      await Api.instance.post('/recordings/${init['id']}/complete/');
    } on ApiError catch (e) {
      throw UploadFailure(e.message, everywhere: _notAboutThisFile(e.status));
    }
  }

  /// No connection, the server or storage is down, or the login ran out: waiting is the only fix.
  static bool _notAboutThisFile(int? status) => status == null || status == 401 || status >= 500;
}

class _OnResume with WidgetsBindingObserver {
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) UploadQueue.flush(force: true);
  }
}

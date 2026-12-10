import 'dart:async';
import 'dart:io';

import 'package:path_provider/path_provider.dart';
import 'package:phone_state/phone_state.dart';
import 'package:record/record.dart';
import 'package:url_launcher/url_launcher.dart';

import 'upload_queue.dart';

/// Records the agent's microphone while a normal phone call is in progress.
///
/// IMPORTANT LIMITATION: since Android 10 a third-party app cannot capture the *other party's*
/// audio from the call stream. This records via the microphone, so the customer is only audible
/// if the call is on SPEAKERPHONE. For clean two-sided recordings use cloud telephony instead.
class CallRecorder {
  final _rec = AudioRecorder();
  StreamSubscription<PhoneState>? _sub;
  String? _path;
  DateTime? _start;
  int? _leadId;
  bool _consent = false;
  bool _sawCallStart = false;
  void Function()? onCallEnded;

  bool get isRecording => _path != null;
  Duration get elapsed => _start == null ? Duration.zero : DateTime.now().difference(_start!);

  Future<bool> start({required int leadId, required String phone, required bool consentAnnounced}) async {
    if (!await _rec.hasPermission()) return false;
    final dir = await getApplicationSupportDirectory(); // app-private storage, not visible to other apps
    _path = '${dir.path}/call_${DateTime.now().millisecondsSinceEpoch}.m4a';
    await _rec.start(
      const RecordConfig(
        encoder: AudioEncoder.aacLc,
        bitRate: 64000,
        sampleRate: 22050,
        numChannels: 1,
        androidConfig: AndroidRecordConfig(
          audioSource: AndroidAudioSource.mic,
          service: AndroidService(title: 'Recording call', content: 'CS Promoters is recording this call'),
        ),
      ),
      path: _path!,
    );
    _start = DateTime.now();
    _leadId = leadId;
    _consent = consentAnnounced;
    _sawCallStart = false;
    // Auto-stop when the call finishes.
    _sub = PhoneState.stream.listen((s) {
      if (s.status == PhoneStateStatus.CALL_STARTED) _sawCallStart = true;
      if (s.status == PhoneStateStatus.CALL_ENDED && _sawCallStart) onCallEnded?.call();
    });
    await launchUrl(Uri(scheme: 'tel', path: phone));
    return true;
  }

  bool _stopping = false;

  /// Stops the recording and puts the file in the upload queue, which saves it on the phone straight away and uploads
  /// it in the background (retrying by itself if that fails). Returns the recorded seconds.
  Future<int> stopAndQueue() async {
    if (_stopping || _path == null) return 0; // the call-ended signal and the stop button can both fire
    _stopping = true;
    try {
      await _sub?.cancel();
      _sub = null;
      final path = await _rec.stop();
      final secs = elapsed.inSeconds;
      final started = _start ?? DateTime.now();
      final lead = _leadId;
      final consent = _consent;
      _path = null;
      _start = null;
      if (path != null && lead != null && await File(path).exists()) {
        await UploadQueue.add(PendingUpload(path, lead, 'audio/mp4', started.toUtc().toIso8601String(), secs, consent, 'app'));
      }
      return secs;
    } finally {
      _stopping = false;
    }
  }

  Future<void> dispose() async {
    await _sub?.cancel();
    await _rec.dispose();
  }
}

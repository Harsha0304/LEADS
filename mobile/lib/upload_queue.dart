import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';

/// Recordings are queued on disk first, then uploaded directly to S3 with a presigned POST
/// (audio never passes through our server). If the network drops, the item stays queued and is
/// retried on the next app start / call end.
class PendingUpload {
  PendingUpload(this.path, this.leadId, this.contentType, this.startedAt, this.durationSeconds, this.consent, this.source);
  final String path;
  final int leadId;
  final String contentType;
  final String startedAt;
  final int durationSeconds;
  final bool consent;
  final String source; // app | manual

  Map<String, dynamic> toJson() => {
        'path': path, 'lead': leadId, 'ct': contentType, 'at': startedAt, 'dur': durationSeconds, 'consent': consent, 'src': source,
      };
  static PendingUpload fromJson(Map<String, dynamic> j) =>
      PendingUpload(j['path'], j['lead'], j['ct'], j['at'], j['dur'], j['consent'], j['src']);
}

class UploadQueue {
  static const _key = 'upload_queue';
  static bool _busy = false;

  static Future<List<PendingUpload>> _load() async {
    final sp = await SharedPreferences.getInstance();
    return (jsonDecode(sp.getString(_key) ?? '[]') as List).map((e) => PendingUpload.fromJson(e)).toList();
  }

  static Future<void> _save(List<PendingUpload> l) async {
    final sp = await SharedPreferences.getInstance();
    await sp.setString(_key, jsonEncode(l.map((e) => e.toJson()).toList()));
  }

  static Future<int> pendingCount() async => (await _load()).length;

  static Future<void> add(PendingUpload u) async {
    final l = await _load()..add(u);
    await _save(l);
    await flush();
  }

  /// Returns number of items still waiting.
  static Future<int> flush() async {
    if (_busy) return (await _load()).length;
    _busy = true;
    try {
      final remaining = <PendingUpload>[];
      for (final u in await _load()) {
        final f = File(u.path);
        if (!await f.exists()) continue; // file gone; nothing to upload
        try {
          await _upload(u, f);
          await f.delete(); // local copy removed only after S3 + server confirmed
        } catch (_) {
          remaining.add(u);
        }
      }
      await _save(remaining);
      return remaining.length;
    } finally {
      _busy = false;
    }
  }

  static Future<void> _upload(PendingUpload u, File f) async {
    final init = await Api.instance.post('/recordings/init/', {
      'lead': u.leadId,
      'content_type': u.contentType,
      'started_at': u.startedAt,
      'duration_seconds': u.durationSeconds,
      'consent_announced': u.consent,
      'source': u.source,
    });
    final post = init['upload'] as Map<String, dynamic>;
    final fields = Map<String, dynamic>.from(post['fields'] as Map);
    // S3 requires the file part to be last.
    final form = FormData.fromMap({...fields, 'file': await MultipartFile.fromFile(f.path)});
    final res = await Dio().post(post['url'] as String, data: form, options: Options(validateStatus: (s) => s != null && s < 400));
    if (res.statusCode == null || res.statusCode! >= 300) throw 'S3 upload failed';
    await Api.instance.post('/recordings/${init['id']}/complete/');
  }
}

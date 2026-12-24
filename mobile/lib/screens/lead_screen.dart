import 'dart:async';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';

import '../api.dart';
import '../call_recorder.dart';
import '../config.dart';
import '../upload_queue.dart';
import 'sales.dart';

class LeadScreen extends StatefulWidget {
  const LeadScreen({super.key, required this.leadId});
  final int leadId;
  @override
  State<LeadScreen> createState() => _LeadScreenState();
}

class _LeadScreenState extends State<LeadScreen> {
  Map? _lead;
  List _acts = [];
  List _fus = [];
  String _fuKind = 'call';
  final _recorder = CallRecorder();
  Timer? _ticker;
  final _note = TextEditingController();
  String? _status;

  @override
  void initState() {
    super.initState();
    _recorder.onCallEnded = _finishCall;
    _load();
  }

  @override
  void dispose() {
    _ticker?.cancel();
    _recorder.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final l = await Api.instance.get('/leads/${widget.leadId}/');
    final a = await Api.instance.get('/leads/${widget.leadId}/activities/');
    final f = await Api.instance.get('/followups/', query: {'lead': widget.leadId, 'done': 'false'}).catchError((_) => []);
    if (!mounted) return;
    setState(() { _lead = l; _acts = a; _fus = [for (final x in f) if (x['done'] != true) x]; _status = l['status']; });
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  Future<void> _callAndRecord() async {
    // Consent gate: agent must confirm the customer is told the call is recorded.
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Recording notice'),
        content: const Text('Tell the customer at the start: "This call is being recorded for quality and record-keeping."\n\n'
            'Put the call on SPEAKERPHONE so the customer can be recorded.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('I will announce it')),
        ],
      ),
    );
    if (ok != true) return;
    final mic = await Permission.microphone.request();
    await Permission.phone.request();
    await Permission.notification.request();
    if (!mic.isGranted) return _snack('Microphone permission is required');
    // _lead['phone'] is masked for agents (+91••••••3210), so it must never be dialled: ask the server for the real one.
    final String phone;
    try {
      phone = '${(await Api.instance.post('/leads/${widget.leadId}/dial/'))['phone']}';
    } catch (e) {
      return _snack('$e');
    }
    final started = await _recorder.start(leadId: widget.leadId, phone: phone, consentAnnounced: true);
    if (!started) return _snack('Could not start recording');
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
    setState(() {});
  }

  Future<void> _finishCall() async {
    if (!_recorder.isRecording) return;
    _ticker?.cancel();
    final secs = await _recorder.stopAndQueue();
    if (!mounted) return;
    setState(() {});
    _snack('Call recorded (${secs ~/ 60}m ${secs % 60}s). Saved on your phone, uploading…');
    final left = await UploadQueue.flush(force: true); // joins the upload that is already running
    if (!mounted) return;
    final why = UploadQueue.status.value.lastError;
    _snack(left == 0 ? 'Recording uploaded.' : 'Recording is safe on your phone. ${why.isEmpty ? '' : '$why '}It will upload by itself when this is fixed.');
  }

  /// Fallback: pick an existing audio file (e.g. from the phone's own recorder) and upload it.
  Future<void> _uploadExisting() async {
    final r = await FilePicker.platform.pickFiles(type: FileType.audio);
    final src = r?.files.single.path;
    if (src == null) return;
    final ext = src.split('.').last.toLowerCase();
    const types = {'m4a': 'audio/mp4', 'mp3': 'audio/mpeg', 'aac': 'audio/aac', 'wav': 'audio/wav', 'ogg': 'audio/ogg', '3gp': 'audio/3gpp'};
    if (!types.containsKey(ext)) return _snack('Unsupported audio format');
    final dir = await getApplicationSupportDirectory();
    final copy = await File(src).copy('${dir.path}/manual_${DateTime.now().millisecondsSinceEpoch}.$ext');
    await UploadQueue.add(PendingUpload(copy.path, widget.leadId, types[ext]!, File(src).lastModifiedSync().toUtc().toIso8601String(), 0, false, 'manual'));
    _snack('Saved on your phone and uploading. If it cannot upload now it will retry by itself.');
  }

  /// Preferred path: the office line rings this phone, then connects the customer. Exotel records both sides.
  Future<void> _callViaOfficeLine() async {
    try {
      final r = await Api.instance.post('/leads/${widget.leadId}/call/');
      _snack(r['detail']);
    } catch (e) {
      _snack('$e');
    }
  }

  Future<void> _saveUpdate() async {
    if (_note.text.trim().isEmpty && _status == _lead!['status']) return;
    try {
      await Api.instance.post('/leads/${widget.leadId}/activities/', {
        'body': _note.text.trim(),
        'kind': 'call',
        if (_status != _lead!['status']) 'status': _status,
      });
      _note.clear();
      _load();
    } catch (e) {
      _snack('$e');
    }
  }

  Future<void> _scheduleFollowUp() async {
    final d = await pickDateTime(context);
    if (d == null) return;
    final due = d.toUtc().toIso8601String();
    try {
      await Api.instance.post('/leads/${widget.leadId}/followup/', {'due_at': due, 'note': _note.text.trim(), 'kind': _fuKind});
      _snack('Follow-up scheduled');
      _load();
    } catch (e) {
      _snack('$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final l = _lead;
    if (l == null) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    final rec = _recorder.isRecording;
    final e = _recorder.elapsed;
    return Scaffold(
      appBar: AppBar(title: Text(l['name'] == '' ? l['phone'] : l['name'])),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text(l['phone'], style: Theme.of(context).textTheme.titleLarge),
        Text([l['city'], l['interest'], if (l['budget'] != '') 'Budget: ${l['budget']}'].where((s) => s != '').join(' · ')),
        if (l['message'] != '') Padding(padding: const EdgeInsets.only(top: 8), child: Text('“${l['message']}”', style: const TextStyle(fontStyle: FontStyle.italic))),
        const SizedBox(height: 16),
        if (!rec && Api.instance.can('calls.office_line')) FilledButton.icon(onPressed: _callViaOfficeLine, icon: const Icon(Icons.support_agent), label: const Text('Call via office line (best quality)')),
        if (!rec && Api.instance.can('calls.office_line')) const SizedBox(height: 8),
        if (!rec && Api.instance.can('calls.sim_record'))
          Row(children: [
            Expanded(child: OutlinedButton.icon(onPressed: _callAndRecord, icon: const Icon(Icons.phone), label: const Text('Call from SIM & record'))),
            const SizedBox(width: 8),
            IconButton.outlined(onPressed: _uploadExisting, icon: const Icon(Icons.upload_file), tooltip: 'Upload existing recording'),
          ])
        else
          FilledButton.icon(
            style: FilledButton.styleFrom(backgroundColor: Colors.red),
            onPressed: _finishCall,
            icon: const Icon(Icons.stop),
            label: Text('Recording ${e.inMinutes}:${(e.inSeconds % 60).toString().padLeft(2, '0')} · tap to stop & upload'),
          ),
        if (Api.instance.can('whatsapp.personal') || Api.instance.can('documents.share')) ...[
          const SizedBox(height: 8),
          Row(children: [
            if (Api.instance.can('whatsapp.personal'))
              Expanded(child: FilledButton.icon(style: FilledButton.styleFrom(backgroundColor: const Color(0xFF1F9D55)), onPressed: () async { await openWhatsApp(context, l); _load(); }, icon: const Icon(Icons.chat), label: const Text('WhatsApp'))),
            if (Api.instance.can('whatsapp.personal') && Api.instance.can('documents.share')) const SizedBox(width: 8),
            if (Api.instance.can('documents.share'))
              Expanded(child: OutlinedButton.icon(onPressed: () async { await shareBrochure(context, l); _load(); }, icon: const Icon(Icons.share), label: const Text('Brochure'))),
          ]),
        ],
        const Divider(height: 32),
        DropdownButtonFormField<String>(
          initialValue: _status,
          items: [for (final s in statuses.entries) DropdownMenuItem(value: s.key, child: Text(s.value))],
          onChanged: (v) => setState(() => _status = v),
          decoration: const InputDecoration(labelText: 'Status'),
        ),
        TextField(controller: _note, maxLines: 3, decoration: const InputDecoration(labelText: 'What did the customer say?')),
        const SizedBox(height: 8),
        Wrap(spacing: 6, children: [for (final k in fuKinds.entries) ChoiceChip(label: Text(k.value), selected: _fuKind == k.key, onSelected: (_) => setState(() => _fuKind = k.key))]),
        const SizedBox(height: 8),
        Row(children: [
          Expanded(child: FilledButton(onPressed: _saveUpdate, child: const Text('Save update'))),
          const SizedBox(width: 8),
          Expanded(child: OutlinedButton.icon(onPressed: _scheduleFollowUp, icon: const Icon(Icons.alarm_add), label: const Text('Follow-up'))),
        ]),
        if (_fus.isNotEmpty) ...[
          const Divider(height: 32),
          Text('Follow-ups', style: Theme.of(context).textTheme.titleMedium),
          for (final f in _fus)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: Text('${fuKinds[f['kind']] ?? 'Follow-up'} · ${DateFormat('d MMM, h:mm a').format(DateTime.parse(f['due_at']).toLocal())}'),
              subtitle: '${f['note']}'.isEmpty ? null : Text('${f['note']}'),
              trailing: TextButton(onPressed: () async { if (await closeFollowUp(context, f)) _load(); }, child: const Text('Done')),
            ),
        ],
        const Divider(height: 32),
        Text('Timeline', style: Theme.of(context).textTheme.titleMedium),
        for (final a in _acts)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            title: Text(a['body'] == '' ? (statuses[a['status_after']] ?? '') : a['body']),
            subtitle: Text('${DateFormat('d MMM, h:mm a').format(DateTime.parse(a['created_at']).toLocal())} · ${a['user_name'] ?? 'System'}'),
          ),
      ]),
    );
  }
}

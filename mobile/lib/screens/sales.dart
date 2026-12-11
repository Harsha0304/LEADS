// Adding a lead by hand, WhatsApp from the agent's own phone, sharing brochures and closing follow-ups.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../config.dart';

const fuKinds = {'call': 'Call back', 'site_visit': 'Site visit', 'meeting': 'Meeting', 'whatsapp': 'WhatsApp', 'other': 'Other'};
const outcomes = {
  'connected': 'Spoke to the customer', 'no_answer': 'No answer', 'interested': 'Interested', 'visit_done': 'Site visit done',
  'not_interested': 'Not interested', 'rescheduled': 'Asked to call later', 'other': 'Other',
};

void _snack(BuildContext c, String m) => ScaffoldMessenger.of(c).showSnackBar(SnackBar(content: Text(m)));

Future<DateTime?> pickDateTime(BuildContext c) async {
  final d = await showDatePicker(context: c, firstDate: DateTime.now(), lastDate: DateTime.now().add(const Duration(days: 365)), initialDate: DateTime.now());
  if (d == null || !c.mounted) return null;
  final t = await showTimePicker(context: c, initialTime: const TimeOfDay(hour: 10, minute: 0));
  if (t == null) return null;
  return DateTime(d.year, d.month, d.day, t.hour, t.minute);
}

// ───────────── Add a lead ─────────────
class AddLeadScreen extends StatefulWidget {
  const AddLeadScreen({super.key});
  @override
  State<AddLeadScreen> createState() => _AddLeadState();
}

class _AddLeadState extends State<AddLeadScreen> {
  final _f = {for (final k in ['name', 'phone', 'city', 'interest', 'budget', 'message']) k: TextEditingController()};
  List _sources = [], _projects = [];
  int? _source, _project;
  DateTime? _followAt;
  String _followKind = 'call';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    Api.instance.get('/sources/').then((s) => setState(() => _sources = [for (final x in s) if (x['kind'] == 'manual' || x['kind'] == 'website') x])).catchError((_) {});
    Api.instance.get('/projects/').then((p) => setState(() => _projects = p)).catchError((_) {});
  }

  Future<void> _save() async {
    if (_f['phone']!.text.replaceAll(RegExp(r'\D'), '').length < 10) return _snack(context, 'Enter a 10-digit mobile number');
    setState(() => _busy = true);
    try {
      final l = await Api.instance.post('/leads/', {
        for (final e in _f.entries) e.key: e.value.text.trim(),
        if (_source != null) 'source': _source,
        if (_project != null) 'project': _project,
        if (_followAt != null) 'followup_at': _followAt!.toUtc().toIso8601String(),
        if (_followAt != null) 'followup_kind': _followKind,
      });
      if (mounted) Navigator.pop(context, l['id']);
    } catch (e) {
      if (mounted) _snack(context, '$e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _tf(String k, String label, {TextInputType? type, int lines = 1}) =>
      TextField(controller: _f[k], keyboardType: type, maxLines: lines, decoration: InputDecoration(labelText: label));

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Add a lead')),
        body: ListView(padding: const EdgeInsets.all(16), children: [
          _tf('name', 'Name'),
          _tf('phone', 'Mobile number *', type: TextInputType.phone),
          DropdownButtonFormField<int?>(
            initialValue: _source,
            decoration: const InputDecoration(labelText: 'Where did they come from?'),
            items: [const DropdownMenuItem(value: null, child: Text('Manual entry')), for (final s in _sources) if (s['name'] != 'Manual entry') DropdownMenuItem(value: s['id'] as int, child: Text('${s['name']}'))],
            onChanged: (v) => setState(() => _source = v),
          ),
          DropdownButtonFormField<int?>(
            initialValue: _project,
            decoration: const InputDecoration(labelText: 'Project'),
            items: [const DropdownMenuItem(value: null, child: Text('Not decided')), for (final p in _projects) DropdownMenuItem(value: p['id'] as int, child: Text('${p['name']}'))],
            onChanged: (v) => setState(() => _project = v),
          ),
          _tf('city', 'City'),
          _tf('interest', 'Looking for (plot, villa…)'),
          _tf('budget', 'Budget'),
          _tf('message', 'Notes', lines: 2),
          const SizedBox(height: 12),
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.alarm_add),
            title: Text(_followAt == null ? 'First follow-up (optional)' : '${fuKinds[_followKind]} · ${_followAt!.day}/${_followAt!.month} ${TimeOfDay.fromDateTime(_followAt!).format(context)}'),
            trailing: _followAt == null ? null : IconButton(icon: const Icon(Icons.clear), onPressed: () => setState(() => _followAt = null)),
            onTap: () async { final d = await pickDateTime(context); if (d != null) setState(() => _followAt = d); },
          ),
          if (_followAt != null)
            Wrap(spacing: 6, children: [for (final k in fuKinds.entries) ChoiceChip(label: Text(k.value), selected: _followKind == k.key, onSelected: (_) => setState(() => _followKind = k.key))]),
          const SizedBox(height: 16),
          FilledButton(onPressed: _busy ? null : _save, child: Text(_busy ? 'Saving…' : 'Add lead')),
        ]),
      );
}

// ───────────── WhatsApp from own phone ─────────────
String fillMessage(String body, Map<String, String> v) => body.replaceAllMapped(RegExp(r'\{(\w+)\}'), (m) => v[m[1]] ?? m[0]!);

Future<void> openWhatsApp(BuildContext context, Map lead, {String link = ''}) async {
  final quick = await Api.instance.get('/whatsapp/quick-messages/').catchError((_) => []);
  final name = '${lead['name']}'.isEmpty ? 'there' : '${lead['name']}';
  final me = await Api.instance.userName() ?? '';
  final vars = {'name': name, 'first_name': name.split(' ').first, 'project': '${lead['project_name'] ?? lead['interest'] ?? ''}'.isEmpty ? 'our project' : '${lead['project_name'] ?? lead['interest']}', 'agent': me, 'agent_phone': '', 'link': link};
  final text = TextEditingController(text: link.isEmpty ? '' : 'Hello ${vars['first_name']}, here are the details you asked for: $link\n- $me, CS Promoters');
  var reply = false;
  if (!context.mounted) return;
  await showModalBottomSheet(
    context: context,
    isScrollControlled: true,
    builder: (c) => StatefulBuilder(builder: (c, set) => Padding(
      padding: EdgeInsets.fromLTRB(16, 16, 16, MediaQuery.of(c).viewInsets.bottom + 16),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SegmentedButton<bool>(
          segments: const [ButtonSegment(value: false, label: Text('Send message')), ButtonSegment(value: true, label: Text('Customer replied'))],
          selected: {reply},
          onSelectionChanged: (s) => set(() => reply = s.first),
        ),
        const SizedBox(height: 8),
        if (!reply && quick is List && quick.isNotEmpty)
          Wrap(spacing: 6, children: [for (final q in quick) ActionChip(label: Text('${q['title']}'), onPressed: () => set(() => text.text = fillMessage('${q['body']}', vars)))]),
        TextField(controller: text, maxLines: 6, minLines: 3, decoration: InputDecoration(hintText: reply ? 'What did the customer write back?' : 'Message')),
        const SizedBox(height: 8),
        Text(reply ? 'Saved on the lead so your team can see it.' : 'Opens WhatsApp with the message ready; press send there. It is saved on the lead.', style: Theme.of(c).textTheme.bodySmall),
        const SizedBox(height: 8),
        FilledButton.icon(
          icon: Icon(reply ? Icons.check : Icons.send),
          label: Text(reply ? 'Save reply' : 'Open WhatsApp'),
          onPressed: () async {
            if (text.text.trim().isEmpty) return;
            try {
              final r = await Api.instance.post('/whatsapp/leads/${lead['id']}/personal/', {'text': text.text.trim(), 'direction': reply ? 'in' : 'out'});
              if (c.mounted) Navigator.pop(c);
              if (!reply && r['url'] != null) await launchUrl(Uri.parse(r['url']), mode: LaunchMode.externalApplication);
            } catch (e) {
              if (c.mounted) _snack(c, '$e');
            }
          },
        ),
      ]),
    )),
  );
}

// ───────────── Share a brochure ─────────────
Future<void> shareBrochure(BuildContext context, Map lead) async {
  final List projects = await Api.instance.get('/projects/');
  if (!context.mounted) return;
  final docs = [for (final p in projects) if (lead['project'] == null || p['id'] == lead['project']) for (final d in p['documents']) {...d, 'project_name': p['name']}];
  if (docs.isEmpty) return _snack(context, 'No brochures uploaded for this project yet.');
  final doc = await showModalBottomSheet<Map>(
    context: context,
    builder: (c) => ListView(shrinkWrap: true, children: [
      const ListTile(title: Text('Send which file?')),
      for (final d in docs) ListTile(leading: const Icon(Icons.description_outlined), title: Text('${d['title']}'), subtitle: Text('${d['project_name']}'), onTap: () => Navigator.pop(c, d)),
    ]),
  );
  if (doc == null) return;
  try {
    final s = await Api.instance.post('/leads/${lead['id']}/shares/', {'document': doc['id']});
    final link = '$apiUrl${s['path']}';
    if (!context.mounted) return;
    final how = await showModalBottomSheet<String>(
      context: context,
      builder: (c) => Column(mainAxisSize: MainAxisSize.min, children: [
        ListTile(title: const Text('Link ready'), subtitle: Text(link)),
        ListTile(leading: const Icon(Icons.chat), title: const Text('Send on WhatsApp'), onTap: () => Navigator.pop(c, 'wa')),
        ListTile(leading: const Icon(Icons.copy), title: const Text('Copy link'), onTap: () => Navigator.pop(c, 'copy')),
      ]),
    );
    if (!context.mounted) return;
    if (how == 'wa') await openWhatsApp(context, {...lead, 'project_name': doc['project_name']}, link: link);
    if (how == 'copy') { await Clipboard.setData(ClipboardData(text: link)); if (context.mounted) _snack(context, 'Link copied'); }
  } catch (e) {
    if (context.mounted) _snack(context, '$e');
  }
}

// ───────────── Close a follow-up ─────────────
Future<bool> closeFollowUp(BuildContext context, Map fu) async {
  String? outcome;
  DateTime? next;
  var nextKind = '${fu['kind'] ?? 'call'}';
  final note = TextEditingController();
  final ok = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    builder: (c) => StatefulBuilder(builder: (c, set) => Padding(
      padding: EdgeInsets.fromLTRB(16, 16, 16, MediaQuery.of(c).viewInsets.bottom + 16),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('What happened?', style: Theme.of(c).textTheme.titleMedium),
        Wrap(spacing: 6, children: [for (final o in outcomes.entries) ChoiceChip(label: Text(o.value), selected: outcome == o.key, onSelected: (_) => set(() => outcome = o.key))]),
        TextField(controller: note, decoration: const InputDecoration(hintText: 'Short note (optional)')),
        const SizedBox(height: 8),
        Text('Next follow-up', style: Theme.of(c).textTheme.titleSmall),
        Wrap(spacing: 6, children: [
          ActionChip(label: const Text('Tomorrow 10 AM'), onPressed: () { final t = DateTime.now().add(const Duration(days: 1)); set(() => next = DateTime(t.year, t.month, t.day, 10)); }),
          ActionChip(label: const Text('In 3 days'), onPressed: () { final t = DateTime.now().add(const Duration(days: 3)); set(() => next = DateTime(t.year, t.month, t.day, 10)); }),
          ActionChip(label: const Text('Pick…'), onPressed: () async { final d = await pickDateTime(c); if (d != null) set(() => next = d); }),
        ]),
        if (next != null) ...[
          Text('${next!.day}/${next!.month} ${TimeOfDay.fromDateTime(next!).format(c)}'),
          Wrap(spacing: 6, children: [for (final k in fuKinds.entries) ChoiceChip(label: Text(k.value), selected: nextKind == k.key, onSelected: (_) => set(() => nextKind = k.key))]),
        ],
        const SizedBox(height: 12),
        FilledButton(
          child: const Text('Mark done'),
          onPressed: () async {
            try {
              await Api.instance.patch('/followups/${fu['id']}/', {
                'done': true, if (outcome != null) 'outcome': outcome, 'outcome_note': note.text.trim(),
                if (next != null) 'next_due_at': next!.toUtc().toIso8601String(), if (next != null) 'next_kind': nextKind,
              });
              if (c.mounted) Navigator.pop(c, true);
            } catch (e) {
              if (c.mounted) _snack(c, '$e');
            }
          },
        ),
      ]),
    )),
  );
  return ok == true;
}

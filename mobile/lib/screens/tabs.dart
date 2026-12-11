import 'dart:async';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../api.dart';
import '../config.dart';
import '../presence.dart';
import '../upload_queue.dart';
import 'lead_screen.dart';
import 'sales.dart';

final _fmt = DateFormat('d MMM, h:mm a');
String _title(Map l) => (l['name'] ?? '') == '' ? '${l['phone']}' : '${l['name']}';
void _openLead(BuildContext c, int id, VoidCallback after) =>
    Navigator.of(c).push(MaterialPageRoute(builder: (_) => LeadScreen(leadId: id))).then((_) => after());

/// Shared loader: fetch once, pull-to-refresh, optional auto refresh.
abstract class _Loading<T extends StatefulWidget> extends State<T> {
  bool loading = true;
  String? error;
  Duration? every;
  Timer? _t;
  Future<void> fetch();

  @override
  void initState() {
    super.initState();
    reload();
    if (every != null) _t = Timer.periodic(every!, (_) => reload(quiet: true));
  }

  @override
  void dispose() {
    _t?.cancel();
    super.dispose();
  }

  Future<void> reload({bool quiet = false}) async {
    if (!quiet) setState(() => loading = true);
    try {
      await fetch();
      error = null;
    } catch (e) {
      error = '$e';
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Widget list(List<Widget> kids, {String empty = 'Nothing here'}) {
    if (loading && kids.isEmpty) return const Center(child: CircularProgressIndicator());
    return RefreshIndicator(
      onRefresh: reload,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: kids.isEmpty ? [Padding(padding: const EdgeInsets.all(32), child: Center(child: Text(error ?? empty)))] : kids,
      ),
    );
  }
}

// ───────────── Today: shift, KPIs, what to do next ─────────────
class TodayTab extends StatefulWidget {
  const TodayTab({super.key, required this.onGoTo});
  final void Function(int) onGoTo;
  @override
  State<TodayTab> createState() => _TodayState();
}

class _TodayState extends _Loading<TodayTab> {
  Map k = {};
  Timer? _tick;

  @override
  void initState() {
    super.initState();
    _tick = Timer.periodic(const Duration(seconds: 30), (_) => mounted ? setState(() {}) : null);
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  @override
  Future<void> fetch() async {
    final d = await Api.instance.get('/dashboard/');
    k = d['kpis'] ?? d;
    UploadQueue.flush(force: true); // pulling to refresh also retries any recording still on the phone
  }

  @override
  Widget build(BuildContext context) {
    final w = Presence.instance.workedSeconds;
    Widget tile(String label, Object? v, IconData i) => Expanded(
        child: Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Icon(i, size: 20), const SizedBox(height: 8), Text('${v ?? 0}', style: Theme.of(context).textTheme.headlineSmall), Text(label, style: Theme.of(context).textTheme.bodySmall)]))));
    return list([
      Card(
        margin: const EdgeInsets.all(12),
        color: Theme.of(context).colorScheme.primaryContainer,
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Row(children: [
            const Icon(Icons.timer_outlined, size: 32),
            const SizedBox(width: 14),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Worked today'),
              Text('${w ~/ 3600}h ${(w % 3600 ~/ 60).toString().padLeft(2, '0')}m', style: Theme.of(context).textTheme.headlineMedium),
            ])),
            const Chip(avatar: Icon(Icons.circle, size: 10, color: Colors.green), label: Text('On shift')),
          ]),
        ),
      ),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: Row(children: [
        tile('My open leads', k['my_open'] ?? k['open'], Icons.people),
        tile('Follow-ups due', k['followups_due'] ?? k['due_today'], Icons.alarm),
      ])),
      Padding(padding: const EdgeInsets.fromLTRB(8, 0, 8, 8), child: Row(children: [
        tile('Calls today', k['calls_today'], Icons.phone),
        tile('Won this month', k['won_month'] ?? k['won'], Icons.emoji_events),
      ])),
      if (Api.instance.can('leads.claim'))
        ListTile(leading: const Icon(Icons.local_fire_department, color: Colors.deepOrange), title: const Text('Claim new leads'), subtitle: const Text('First to tap owns the lead'), trailing: const Icon(Icons.chevron_right), onTap: () => widget.onGoTo(1)),
    ]);
  }
}

// ───────────── New leads (claim pool) ─────────────
class PoolTab extends StatefulWidget {
  const PoolTab({super.key});
  @override
  State<PoolTab> createState() => _PoolState();
}

class _PoolState extends _Loading<PoolTab> {
  List rows = [];
  _PoolState() { every = const Duration(seconds: 10); }

  @override
  Future<void> fetch() async {
    final d = await Api.instance.get('/leads/', query: {'pool': 1, 'page_size': 50, 'ordering': '-created_at'});
    rows = d['results'];
  }

  Future<void> claim(Map l) async {
    try {
      await Api.instance.post('/leads/${l['id']}/claim/');
      if (mounted) _openLead(context, l['id'], reload);
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
      reload();
    }
  }

  @override
  Widget build(BuildContext context) => list([
        for (final l in rows)
          Card(
            margin: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(_title(l), style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 4),
                Text([l['city'], l['interest'], if ('${l['budget']}'.isNotEmpty) '₹${l['budget']}'].where((s) => '${s ?? ''}'.isNotEmpty).join(' · ')),
                Text('${l['source_name'] ?? 'Lead'} · ${_fmt.format(DateTime.parse(l['created_at']).toLocal())}', style: Theme.of(context).textTheme.bodySmall),
                const SizedBox(height: 10),
                SizedBox(width: double.infinity, child: FilledButton.icon(onPressed: () => claim(l), icon: const Icon(Icons.pan_tool), label: const Text('Claim this lead'))),
              ]),
            ),
          ),
      ], empty: 'No unclaimed leads right now. New ones appear here instantly.');
}

// ───────────── My leads ─────────────
class LeadsTab extends StatefulWidget {
  const LeadsTab({super.key});
  @override
  State<LeadsTab> createState() => _LeadsState();
}

class _LeadsState extends _Loading<LeadsTab> {
  List rows = [];
  String q = '';

  @override
  Future<void> fetch() async {
    final d = await Api.instance.get('/leads/', query: {'ordering': 'next_followup_at', 'page_size': 100, if (q.isNotEmpty) 'search': q});
    rows = d['results'];
  }

  Future<void> _add() async {
    final id = await Navigator.of(context).push<int>(MaterialPageRoute(builder: (_) => const AddLeadScreen()));
    reload();
    if (id != null && mounted) _openLead(context, id, reload);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      floatingActionButton: FloatingActionButton.extended(onPressed: _add, icon: const Icon(Icons.person_add), label: const Text('Add lead')),
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: TextField(
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Search name, phone, city', border: OutlineInputBorder(), isDense: true),
            onSubmitted: (v) { q = v.trim(); reload(); },
          ),
        ),
        Expanded(
          child: list([
            for (final l in rows)
              ListTile(
                title: Text(_title(l)),
                subtitle: Text('${statuses[l['status']] ?? l['status']} · ${l['phone']}'),
                trailing: l['next_followup_at'] == null ? null : Text(_fmt.format(DateTime.parse(l['next_followup_at']).toLocal()), style: const TextStyle(fontSize: 11)),
                onTap: () => _openLead(context, l['id'], reload),
              ),
          ], empty: 'No leads yet. Claim some from the New tab, or add one.'),
        ),
      ]));
}

// ───────────── Follow-ups ─────────────
class FollowUpsTab extends StatefulWidget {
  const FollowUpsTab({super.key});
  @override
  State<FollowUpsTab> createState() => _FollowUpsState();
}

class _FollowUpsState extends _Loading<FollowUpsTab> {
  List rows = [];

  @override
  Future<void> fetch() async => rows = await Api.instance.get('/followups/', query: {'when': 'today'});

  Future<void> _move(Map f) async {
    final d = await pickDateTime(context);
    if (d == null) return;
    try { await Api.instance.patch('/followups/${f['id']}/', {'due_at': d.toUtc().toIso8601String()}); } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e'))); }
    reload();
  }

  @override
  Widget build(BuildContext context) => list([
        for (final f in rows)
          ListTile(
            title: Text('${f['lead_name'] ?? ''}'.isEmpty ? '${f['lead_phone']}' : '${f['lead_name']}'),
            subtitle: Text('${fuKinds[f['kind']] ?? ''} · ${_fmt.format(DateTime.parse(f['due_at']).toLocal())}  ${f['note']}'),
            trailing: Row(mainAxisSize: MainAxisSize.min, children: [
              IconButton(tooltip: 'Reschedule', icon: const Icon(Icons.schedule), onPressed: () => _move(f)),
              IconButton(tooltip: 'Done', icon: const Icon(Icons.check_circle_outline), onPressed: () async { if (await closeFollowUp(context, f)) reload(); }),
            ]),
            tileColor: DateTime.parse(f['due_at']).isBefore(DateTime.now().toUtc()) ? Colors.orange.withValues(alpha: .12) : null,
            onTap: () => _openLead(context, f['lead'], reload),
          ),
      ], empty: 'Nothing due today 🎉');
}

// ───────────── More: leaderboard, shift, account ─────────────
class MoreTab extends StatelessWidget {
  const MoreTab({super.key, required this.onSignOut});
  final Future<void> Function() onSignOut;

  @override
  Widget build(BuildContext context) => ListView(children: [
        FutureBuilder<String?>(future: Api.instance.userName(), builder: (_, s) => ListTile(leading: const CircleAvatar(child: Icon(Icons.person)), title: Text(s.data ?? ''), subtitle: Text(Api.instance.role))),
        if (Api.instance.can('leaderboard.view'))
          ListTile(leading: const Icon(Icons.emoji_events_outlined), title: const Text('Leaderboard'), trailing: const Icon(Icons.chevron_right), onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const LeaderboardScreen()))),
        const ListTile(leading: Icon(Icons.desktop_windows_outlined), title: Text('Reports, pipeline board and settings'), subtitle: Text('Available on the desktop website.')),
        const Divider(),
        ListTile(leading: const Icon(Icons.logout), title: const Text('Clock out & sign out'), onTap: onSignOut),
      ]);
}

class LeaderboardScreen extends StatefulWidget {
  const LeaderboardScreen({super.key});
  @override
  State<LeaderboardScreen> createState() => _LbState();
}

class _LbState extends _Loading<LeaderboardScreen> {
  List rows = [];

  @override
  Future<void> fetch() async => rows = (await Api.instance.get('/reports/leaderboard/'))['results'];

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Leaderboard · this month')),
        body: list([
          for (final r in rows)
            ListTile(
              leading: CircleAvatar(child: Text('${r['rank']}')),
              title: Text('${r['name']}', style: r['id'] == Api.instance.userId ? const TextStyle(fontWeight: FontWeight.bold) : null),
              subtitle: Text('${r['wins']} won · ${r['site_visits']} site visits'),
              trailing: Text('${r['win_rate']}%'),
            ),
        ]),
      );
}

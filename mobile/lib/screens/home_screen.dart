import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../presence.dart';
import '../upload_banner.dart';
import '../upload_queue.dart';
import 'alerts_screen.dart';
import 'login_screen.dart';
import 'tabs.dart';

/// The Android app is the FIELD tool: claim leads, call, log what the customer said, follow up, clock in.
/// Management (reports, pipeline board, settings, integrations, roles, audit) lives on the desktop website.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _tab = 0;
  int _unread = 0;
  Timer? _poll;
  int _lastSeen = -1;
  final _api = Api.instance;

  @override
  void initState() {
    super.initState();
    Presence.instance.addListener(_rebuild);
    Presence.instance.start();
    UploadQueue.start(); // keeps retrying any recording that is still on the phone
    _alerts();
    _poll = Timer.periodic(const Duration(seconds: 20), (_) => _alerts());
  }

  @override
  void dispose() {
    _poll?.cancel();
    Presence.instance.removeListener(_rebuild);
    super.dispose();
  }

  void _rebuild() { if (mounted) setState(() {}); }

  Future<void> _alerts() async {
    try {
      final d = await _api.get('/notifications/');
      final List r = d['results'];
      final top = r.isEmpty ? 0 : r.map<int>((n) => n['id'] as int).reduce((a, b) => a > b ? a : b);
      if (_lastSeen >= 0 && top > _lastSeen && mounted) {
        final fresh = r.firstWhere((n) => n['id'] > _lastSeen && n['is_read'] == false, orElse: () => null);
        if (fresh != null) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${fresh['title']}'), action: SnackBarAction(label: 'Open', onPressed: _openAlerts)));
      }
      _lastSeen = top;
      if (mounted) setState(() => _unread = d['unread']);
    } catch (_) {}
  }

  void _openAlerts() => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const AlertsScreen())).then((_) => _alerts());

  Future<void> _signOut() async {
    Presence.instance.stop();
    await _api.logout();
    if (mounted) Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => const LoginScreen()));
  }

  @override
  Widget build(BuildContext context) {
    final p = Presence.instance;
    final tabs = <({String label, IconData icon, Widget page})>[
      (label: 'Today', icon: Icons.today, page: TodayTab(onGoTo: (i) => setState(() => _tab = i))),
      if (_api.can('leads.claim')) (label: 'New', icon: Icons.local_fire_department, page: const PoolTab()),
      (label: 'My leads', icon: Icons.people, page: const LeadsTab()),
      (label: 'Follow-ups', icon: Icons.alarm, page: const FollowUpsTab()),
      (label: 'More', icon: Icons.menu, page: MoreTab(onSignOut: _signOut)),
    ];
    if (_tab >= tabs.length) _tab = 0;
    return Scaffold(
      appBar: AppBar(
        title: Text(tabs[_tab].label == 'Today' ? 'CS Leads Management' : tabs[_tab].label),
        actions: [
          IconButton(
            onPressed: _openAlerts,
            icon: Badge(isLabelVisible: _unread > 0, label: Text('$_unread'), child: const Icon(Icons.notifications_outlined)),
            tooltip: 'Alerts',
          ),
        ],
      ),
      body: Column(children: [
        if (p.trackLocation)
          MaterialBanner(
            backgroundColor: p.locationState == 'on' ? Colors.indigo.shade50 : Colors.amber.shade50,
            leading: Icon(p.locationState == 'on' ? Icons.location_on : Icons.location_off),
            content: Text(switch (p.locationState) {
              'on' => 'Location sharing is on. Your administrator enabled it while you are signed in.',
              'denied' => 'Location is blocked. Turn it on in phone settings so your administrator can see your field status.',
              _ => 'Your administrator enabled location sharing. Please allow location access.',
            }),
            actions: const [SizedBox.shrink()],
          ),
        const UploadBanner(),
        Expanded(child: tabs[_tab].page),
      ]),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: [for (final t in tabs) NavigationDestination(icon: Icon(t.icon), label: t.label)],
      ),
    );
  }
}

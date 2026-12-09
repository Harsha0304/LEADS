import 'package:flutter/material.dart';

import '../api.dart';
import 'lead_screen.dart';

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({super.key});
  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  List _rows = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final d = await Api.instance.get('/notifications/');
      if (mounted) setState(() => _rows = d['results']);
    } catch (_) {} finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _claim(Map n) async {
    try {
      await Api.instance.post('/leads/${n['lead']}/claim/');
      if (!mounted) return;
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => LeadScreen(leadId: n['lead'])));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
      _load();
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Alerts'), actions: [
          TextButton(onPressed: () async { await Api.instance.post('/notifications/read/', {}); _load(); }, child: const Text('Mark all read')),
        ]),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : _rows.isEmpty
                ? const Center(child: Text('You are all caught up 🎉'))
                : RefreshIndicator(
                    onRefresh: _load,
                    child: ListView(children: [
                      for (final n in _rows)
                        ListTile(
                          leading: Icon(n['is_read'] ? Icons.notifications_none : Icons.notifications_active, color: n['is_read'] ? null : Theme.of(context).colorScheme.primary),
                          title: Text('${n['title']}', style: TextStyle(fontWeight: n['is_read'] ? FontWeight.normal : FontWeight.w600)),
                          subtitle: Text('${n['body']}'),
                          trailing: (n['claimable'] == true && Api.instance.can('leads.claim')) ? FilledButton(onPressed: () => _claim(n), child: const Text('Claim')) : null,
                          onTap: n['lead'] == null ? null : () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => LeadScreen(leadId: n['lead']))).then((_) => _load()),
                        ),
                    ]),
                  ),
      );
}

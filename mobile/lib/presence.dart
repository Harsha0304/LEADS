import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:geolocator/geolocator.dart';

import 'api.dart';

/// Keeps the work session alive (shift hours) and, ONLY if an admin enabled it for this user,
/// shares location while the app is open. The user is always shown a banner when sharing is on.
class Presence extends ChangeNotifier with WidgetsBindingObserver {
  Presence._();
  static final instance = Presence._();

  Timer? _beat;
  int _worked = 0;
  DateTime? _at;
  bool trackLocation = false;
  String locationState = 'off'; // off | asking | on | denied
  StreamSubscription<Position>? _sub;
  DateTime _lastSent = DateTime.fromMillisecondsSinceEpoch(0);

  int get workedSeconds => _worked + (_at == null ? 0 : DateTime.now().difference(_at!).inSeconds);

  void start() {
    WidgetsBinding.instance.addObserver(this);
    _beat?.cancel();
    _beatNow();
    _beat = Timer.periodic(const Duration(seconds: 60), (_) => _beatNow());
  }

  void stop() {
    WidgetsBinding.instance.removeObserver(this);
    _beat?.cancel();
    _sub?.cancel();
    _sub = null;
    _at = null;
    locationState = 'off';
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.resumed) _beatNow();
  }

  Future<void> _beatNow() async {
    try {
      final d = await Api.instance.post('/attendance/heartbeat/');
      _worked = d['worked_today'] ?? 0;
      _at = DateTime.now();
      trackLocation = d['track_location'] == true;
      notifyListeners();
      _syncLocation();
    } catch (_) {/* offline: try again next minute */}
  }

  Future<void> _syncLocation() async {
    if (!trackLocation) {
      _sub?.cancel();
      _sub = null;
      if (locationState != 'off') { locationState = 'off'; notifyListeners(); }
      return;
    }
    if (_sub != null) return;
    locationState = 'asking';
    notifyListeners();
    var perm = await Geolocator.checkPermission();
    if (perm == LocationPermission.denied) perm = await Geolocator.requestPermission();
    if (perm == LocationPermission.denied || perm == LocationPermission.deniedForever || !await Geolocator.isLocationServiceEnabled()) {
      locationState = 'denied';
      notifyListeners();
      return;
    }
    _sub = Geolocator.getPositionStream(locationSettings: const LocationSettings(accuracy: LocationAccuracy.high, distanceFilter: 40)).listen((p) {
      if (locationState != 'on') { locationState = 'on'; notifyListeners(); }
      if (DateTime.now().difference(_lastSent).inSeconds < 60) return;
      _lastSent = DateTime.now();
      Api.instance.post('/attendance/location/', {'lat': p.latitude, 'lng': p.longitude, 'accuracy': p.accuracy}).catchError((_) => null);
    });
  }
}

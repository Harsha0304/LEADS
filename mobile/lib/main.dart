import 'package:flutter/material.dart';

import 'api.dart';
import 'screens/home_screen.dart';
import 'screens/login_screen.dart';
import 'upload_queue.dart';

final navKey = GlobalKey<NavigatorState>();

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final signedIn = await Api.instance.restore();
  Api.instance.onSignedOut = () => navKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute(builder: (_) => const LoginScreen()), (_) => false);
  if (signedIn) UploadQueue.flush(); // retry anything left from an earlier dropped connection
  runApp(MaterialApp(
    navigatorKey: navKey,
    title: 'CS Leads',
    theme: ThemeData(colorSchemeSeed: const Color(0xFF1F5EFF), useMaterial3: true),
    home: signedIn ? const HomeScreen() : const LoginScreen(),
  ));
}

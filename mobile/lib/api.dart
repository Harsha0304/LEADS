import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'config.dart';

/// JWT client. Tokens are kept in Android Keystore-backed secure storage.
/// Access token expires in 15 min; a 401 triggers one silent refresh, then retries.
class Api {
  Api._();
  static final instance = Api._();

  static const _store = FlutterSecureStorage(aOptions: AndroidOptions(encryptedSharedPreferences: true));
  final Dio _dio = Dio(BaseOptions(baseUrl: '$apiUrl/api', connectTimeout: const Duration(seconds: 15), headers: {'X-Client': 'app'}));
  List<String> perms = [];
  String role = '';
  int userId = 0;

  /// What this person's role allows, set by an admin in Roles & access on the website.
  bool can(String p) => perms.contains(p);

  Future<void> _saveUser(Map u) async {
    perms = List<String>.from(u['permissions'] ?? const []);
    role = '${u['role']}';
    userId = u['id'] ?? 0;
    await _store.write(key: 'perms', value: perms.join(','));
    await _store.write(key: 'role', value: role);
    await _store.write(key: 'uid', value: '$userId');
    await _store.write(key: 'name', value: u['name']);
  }
  String? _access;
  void Function()? onSignedOut;

  Future<bool> restore() async {
    final r = await _store.read(key: 'refresh');
    if (r == null || !await _refresh()) return false;
    perms = ((await _store.read(key: 'perms')) ?? '').split(',').where((e) => e.isNotEmpty).toList();
    role = (await _store.read(key: 'role')) ?? '';
    userId = int.tryParse((await _store.read(key: 'uid')) ?? '') ?? 0;
    try { await _saveUser(await get('/auth/me/')); } catch (_) {}  // pick up any role change made by the admin
    return true;
  }

  Future<void> login(String email, String password) async {
    final res = await Dio(BaseOptions(baseUrl: '$apiUrl/api', validateStatus: (_) => true))
        .post('/auth/login/', data: {'email': email, 'password': password}, options: Options(headers: {'X-Client': 'app'}));
    if (res.statusCode == 403 && '${res.data}'.contains('not allowed')) throw '${res.data['detail']}';
    if (res.statusCode != 200) throw 'Invalid credentials, or too many attempts. Try again later.';
    _access = res.data['access'];
    await _store.write(key: 'refresh', value: res.data['refresh']);
    await _saveUser(res.data['user']);
  }

  Future<void> logout() async {
    try { await post('/attendance/clock-out/'); } catch (_) {}
    _access = null;
    perms = [];
    await _store.delete(key: 'refresh');
  }

  Future<String?> userName() => _store.read(key: 'name');

  Future<bool> _refresh() async {
    final r = await _store.read(key: 'refresh');
    if (r == null) return false;
    try {
      final res = await Dio(BaseOptions(baseUrl: '$apiUrl/api')).post('/auth/refresh/', data: {'refresh': r});
      _access = res.data['access'];
      if (res.data['refresh'] != null) await _store.write(key: 'refresh', value: res.data['refresh']);
      return true;
    } on DioException {
      return false;
    }
  }

  Future<Response> _send(String method, String path, {dynamic data, Map<String, dynamic>? query, bool retry = true}) async {
    try {
      return await _dio.request(path,
          data: data,
          queryParameters: query,
          options: Options(method: method, headers: {if (_access != null) 'Authorization': 'Bearer $_access'}));
    } on DioException catch (e) {
      if (e.response?.statusCode == 401) {
        if (retry && await _refresh()) return _send(method, path, data: data, query: query, retry: false);
        onSignedOut?.call();
      }
      final d = e.response?.data;
      throw (d is Map && d['detail'] != null) ? d['detail'].toString() : (d?.toString() ?? 'Network error');
    }
  }

  Future<dynamic> get(String p, {Map<String, dynamic>? query}) async => (await _send('GET', p, query: query)).data;
  Future<dynamic> post(String p, [dynamic data]) async => (await _send('POST', p, data: data)).data;
  Future<dynamic> patch(String p, dynamic data) async => (await _send('PATCH', p, data: data)).data;
}

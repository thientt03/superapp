import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

const _storage = FlutterSecureStorage();
const _key = 'device_id';

/// Mã ngẫu nhiên tạo 1 lần cho máy này, lưu trong Keychain (iOS, còn khi cài lại app) / Keystore (Android).
/// Server dùng nó để gắn tài khoản với 1 điện thoại chấm công.
Future<String> deviceId() async {
  final saved = await _storage.read(key: _key);
  if (saved != null && saved.isNotEmpty) return saved;
  final r = Random.secure();
  final id = List.generate(32, (_) => r.nextInt(16).toRadixString(16)).join();
  await _storage.write(key: _key, value: id);
  return id;
}

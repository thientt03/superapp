import 'dart:convert';
import 'dart:io' show Platform;

import 'device_id.dart';

import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:flutter/services.dart' show PlatformException;
import 'package:geolocator/geolocator.dart';
import 'package:image_picker/image_picker.dart';

/// Lỗi có thông báo hiển thị cho người dùng.
class CaptureException implements Exception {
  final String message;
  CaptureException(this.message);
}

/// Chụp ảnh bằng camera trong app rồi lấy GPS ngay lúc đó.
/// Trả null khi người dùng huỷ chụp. Server mới là nơi kiểm tra bán kính.
typedef CaptureProof = Future<Map<String, dynamic>?> Function();

Future<Map<String, dynamic>?> captureProof() async {
  if (!await Geolocator.isLocationServiceEnabled()) {
    throw CaptureException('Hãy bật định vị (GPS) để chấm công');
  }
  var perm = await Geolocator.checkPermission();
  if (perm == LocationPermission.denied) {
    perm = await Geolocator.requestPermission();
  }
  if (perm == LocationPermission.denied ||
      perm == LocationPermission.deniedForever) {
    throw CaptureException(
      'Cần cấp quyền vị trí cho app trong Cài đặt để chấm công',
    );
  }

  // chỉ camera, không cho chọn ảnh có sẵn trong thư viện
  final picker = ImagePicker();
  XFile? photo;
  try {
    photo = await picker.pickImage(
      source: ImageSource.camera,
      preferredCameraDevice: CameraDevice.front,
      maxWidth: 1080,
      imageQuality: 60,
    );
  } on PlatformException {
    // simulator không có camera: chỉ bản debug được chọn ảnh thư viện để thử
    if (!kDebugMode) throw CaptureException('Không mở được camera');
    photo = await picker.pickImage(
      source: ImageSource.gallery,
      maxWidth: 1080,
      imageQuality: 60,
    );
  }
  if (photo == null) return null;

  final Position pos;
  try {
    pos = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(
        accuracy: LocationAccuracy.best,
        timeLimit: Duration(seconds: 20),
      ),
    );
  } catch (_) {
    throw CaptureException('Không lấy được vị trí, ra chỗ thoáng rồi thử lại');
  }

  return {
    'lat': pos.latitude,
    'lng': pos.longitude,
    'accuracy_m': pos.accuracy,
    'is_mocked': pos.isMocked,
    'photo': base64Encode(await photo.readAsBytes()),
    'device': _clip(
      '${Platform.operatingSystem} ${Platform.operatingSystemVersion}',
    ),
    'device_id': await deviceId(),
  };
}

String _clip(String s) => s.length <= 200 ? s : s.substring(0, 200);

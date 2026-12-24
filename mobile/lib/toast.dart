import 'package:flutter/material.dart';

import 'api.dart';

OverlayEntry? _current;

// Toast nổi ở đầu màn hình (dưới tai thỏ/thanh trạng thái), không phụ thuộc bottom nav hay bàn phím.
void showToast(BuildContext context, String msg) {
  final overlay = Overlay.maybeOf(context, rootOverlay: true);
  if (overlay == null) return;
  _current?.remove();
  final top = MediaQuery.of(context).padding.top + 12;
  late final OverlayEntry entry;
  entry = OverlayEntry(
    builder: (_) => Positioned(
      top: top,
      left: 40,
      right: 40,
      child: IgnorePointer(
        child: Material(
          color: const Color(0xFF1E293B),
          shape: const StadiumBorder(),
          elevation: 6,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                const Icon(
                  Icons.check_circle,
                  color: Color(0xFF4ADE80),
                  size: 16,
                ),
                const SizedBox(width: 8),
                Flexible(
                  child: Text(
                    msg,
                    style: const TextStyle(color: Colors.white, fontSize: 12),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
  _current = entry;
  overlay.insert(entry);
  Future.delayed(const Duration(milliseconds: 2500), () {
    if (_current == entry) {
      entry.remove();
      _current = null;
    }
  });
}

// 401 đã được ApiClient xử lý (đưa về đăng nhập) nên bỏ qua im lặng.
void toastError(BuildContext context, Object e) {
  if (e is ApiException) {
    if (e.status == 401) return;
    if (e.status == 403 || e.status == 409 || e.status == 422) {
      return showToast(
        context,
        e.detail.isEmpty ? 'Dữ liệu không hợp lệ' : e.detail,
      );
    }
  }
  showToast(context, 'Không thể kết nối máy chủ');
}

import 'dart:async';

import 'package:flutter/material.dart';

import 'ai_chat_sheet.dart';
import 'api.dart';
import 'app_meta.dart';
import 'approvals_screen.dart';
import 'attendance_capture.dart';
import 'attendance_history_screen.dart';
import 'greeting.dart';
import 'models.dart';
import 'settings_screen.dart';
import 'task_detail_screen.dart';
import 'tasks_screen.dart';
import 'toast.dart';

const _primary = Color(0xFFBE094E);
const _slate800 = Color(0xFF1E293B);
const _slate400 = Color(0xFF94A3B8);
const _slate700 = Color(0xFF334155);
const _slate600 = Color(0xFF475569);

class DashboardScreen extends StatefulWidget {
  final ApiClient api;
  final VoidCallback onLogout;
  final CaptureProof capture;
  const DashboardScreen({
    super.key,
    required this.api,
    required this.onLogout,
    this.capture = captureProof,
  });

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  Dashboard? _data;
  bool _loading = true;
  bool _error = false;
  bool _checkingIn = false;
  DateTime _now = DateTime.now();
  Timer? _clock;
  final _chatTick = _Tick();
  final List<ChatMessage> _chat = [
    ChatMessage('Xin chào! Tôi có thể giúp gì cho bạn?', fromUser: false),
  ];

  @override
  void initState() {
    super.initState();
    _clock = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _now = DateTime.now());
    });
    _load();
  }

  @override
  void dispose() {
    _clock?.cancel();
    _chatTick.dispose();
    super.dispose();
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _loading = true;
        _error = false;
      });
    }
    try {
      final d = await widget.api.fetchDashboard();
      if (!mounted) return;
      setState(() {
        _data = d;
        _loading = false;
        _error = false;
      });
    } catch (e) {
      if (!mounted || (e is ApiException && e.status == 401)) return;
      if (!silent) {
        setState(() {
          _loading = false;
          _error = true;
        });
      }
    }
  }

  void _toast(String msg) => showToast(context, msg);

  Future<void> _check() async {
    final a = _data?.attendance;
    if (_checkingIn || a == null || a.checkedOutAt != null) return;
    final kind = a.checkedInAt == null ? 'in' : 'out';
    setState(() => _checkingIn = true);
    try {
      final proof = await widget.capture();
      if (proof == null) {
        if (mounted) setState(() => _checkingIn = false);
        return;
      }
      final d = await widget.api.checkAttendance(kind, proof);
      if (!mounted) return;
      final log = kind == 'in' ? d.checkIn! : d.checkOut!;
      _toast(
        '${kind == 'in' ? 'Chấm vào' : 'Chấm ra'} lúc ${log.at} tại ${log.siteName}',
      );
      await _load(silent: true);
      if (mounted) setState(() => _checkingIn = false);
    } on CaptureException catch (e) {
      if (!mounted) return;
      setState(() => _checkingIn = false);
      _toast(e.message);
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.status == 401) return;
      setState(() => _checkingIn = false);
      if (e.status == 409 || e.status == 422) {
        _toast(e.detail.isEmpty ? 'Dữ liệu chấm công không hợp lệ' : e.detail);
        if (e.status == 409) _load(silent: true);
      } else {
        _toast('Không thể kết nối máy chủ');
      }
    } catch (_) {
      if (!mounted) return;
      setState(() => _checkingIn = false);
      _toast('Không thể kết nối máy chủ');
    }
  }

  void _sendChat(String text) {
    _chat.add(ChatMessage(text, fromUser: true));
    _chatTick.tick();
    // Timer không bị huỷ khi sheet đóng nên tin bot vẫn vào lịch sử
    Timer(const Duration(milliseconds: 600), () {
      if (!mounted) return;
      _chat.add(
        ChatMessage(
          'Trợ lý AI đang được phát triển, vui lòng quay lại sau.',
          fromUser: false,
        ),
      );
      _chatTick.tick();
    });
  }

  void _openChat() => showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (_) =>
        AiChatSheet(messages: _chat, onSend: _sendChat, refresh: _chatTick),
  );

  void _showBell() {
    final n = _data?.unreadCount ?? 0;
    _toast(n > 0 ? 'Bạn có $n thông báo mới' : 'Không có thông báo mới');
  }

  String _hhmm(DateTime t) =>
      '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          _header(),
          Expanded(
            child: Transform.translate(
              offset: const Offset(0, -40),
              child: _body(),
            ),
          ),
        ],
      ),
      bottomNavigationBar: _bottomNav(),
    );
  }

  Widget _header() {
    final user = _data?.user;
    return Container(
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFFC0064F), Color(0xFF9E0540), Color(0xFF7D002F)],
        ),
        borderRadius: BorderRadius.vertical(bottom: Radius.circular(32)),
        boxShadow: [
          BoxShadow(color: Colors.black26, blurRadius: 6, offset: Offset(0, 4)),
        ],
      ),
      child: SafeArea(
        bottom: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 32, 20, 64),
          child: Row(
            children: [
              _avatar(user),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      greeting(_now.hour),
                      style: const TextStyle(
                        fontSize: 12,
                        color: Color(0xFFFECDD3),
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                    Text(
                      user?.fullName ?? '',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 16,
                        color: Colors.white,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.4,
                        height: 1.5,
                      ),
                    ),
                  ],
                ),
              ),
              _logoutButton(),
              const SizedBox(width: 8),
              _bellButton(),
              const SizedBox(width: 8),
              _aiButton(),
            ],
          ),
        ),
      ),
    );
  }

  Widget _avatar(User? user) {
    final name = user?.fullName.trim() ?? '';
    final initial = name.isEmpty
        ? ''
        : name.split(RegExp(r'\s+')).last[0].toUpperCase();
    final fallback = Container(
      color: const Color(0xFFFB7185),
      alignment: Alignment.center,
      child: Text(
        initial,
        style: const TextStyle(
          color: Colors.white,
          fontWeight: FontWeight.w700,
          fontSize: 16,
        ),
      ),
    );
    final url = user?.avatarUrl;
    return SizedBox(
      width: 44,
      height: 44,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              border: Border.all(
                color: Colors.white.withValues(alpha: 0.8),
                width: 2,
              ),
              boxShadow: const [
                BoxShadow(color: Colors.black26, blurRadius: 4),
              ],
            ),
            child: ClipOval(
              child: url == null
                  ? fallback
                  : Image.network(
                      url,
                      fit: BoxFit.cover,
                      errorBuilder: (_, _, _) => fallback,
                    ),
            ),
          ),
          Positioned(
            right: 0,
            bottom: 0,
            child: Container(
              width: 12,
              height: 12,
              decoration: BoxDecoration(
                color: const Color(0xFF34D399),
                shape: BoxShape.circle,
                border: Border.all(color: const Color(0xFF9E0540), width: 2),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _logoutButton() => Semantics(
    label: 'Đăng xuất',
    button: true,
    child: GestureDetector(
      onTap: () async {
        await widget.api.logout();
        widget.onLogout();
      },
      child: Container(
        width: 40,
        height: 40,
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.15),
          shape: BoxShape.circle,
          border: Border.all(color: Colors.white.withValues(alpha: 0.2)),
        ),
        child: const Icon(Icons.logout, size: 20, color: Color(0xFFFFE4E6)),
      ),
    ),
  );

  Widget _bellButton() => GestureDetector(
    onTap: _showBell,
    child: Container(
      width: 40,
      height: 40,
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.15),
        shape: BoxShape.circle,
        border: Border.all(color: Colors.white.withValues(alpha: 0.2)),
      ),
      child: Stack(
        alignment: Alignment.center,
        children: [
          const Icon(
            Icons.notifications_none,
            size: 20,
            color: Color(0xFFFFE4E6),
          ),
          if ((_data?.unreadCount ?? 0) > 0)
            Positioned(
              top: 8,
              right: 8,
              child: Container(
                key: const Key('bell-dot'),
                width: 8,
                height: 8,
                decoration: BoxDecoration(
                  color: const Color(0xFFFB7185),
                  shape: BoxShape.circle,
                  border: Border.all(
                    color: const Color(0xFF9E0540),
                    width: 1.5,
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );

  Widget _aiButton() => GestureDetector(
    onTap: _openChat,
    child: Container(
      width: 40,
      height: 40,
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.bottomLeft,
          end: Alignment.topRight,
          colors: [Color(0xFFFBBF24), Color(0xFFFB7185)],
        ),
        shape: BoxShape.circle,
        border: Border.all(color: Colors.white.withValues(alpha: 0.4)),
        boxShadow: const [BoxShadow(color: Colors.black26, blurRadius: 4)],
      ),
      child: Stack(
        clipBehavior: Clip.none,
        alignment: Alignment.center,
        children: [
          const Icon(Icons.smart_toy_outlined, size: 20, color: Colors.white),
          Positioned(
            top: -2,
            right: -2,
            child: Container(
              width: 12,
              height: 12,
              decoration: BoxDecoration(
                color: const Color(0xFF34D399),
                shape: BoxShape.circle,
                border: Border.all(color: const Color(0xFF9E0540), width: 2),
              ),
            ),
          ),
        ],
      ),
    ),
  );

  Widget _body() {
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_error || _data == null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Không tải được dữ liệu',
              style: TextStyle(color: _slate600, fontWeight: FontWeight.w500),
            ),
            const SizedBox(height: 8),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: _primary),
              onPressed: _load,
              child: const Text('Thử lại'),
            ),
          ],
        ),
      );
    }
    final d = _data!;
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(child: _attendanceCard(d.attendance)),
                const SizedBox(width: 12),
                Expanded(child: _taskCard(d.myTask)),
              ],
            ),
          ),
          const SizedBox(height: 24),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 4),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Text(
                  'Ứng dụng đã ghim',
                  style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w700,
                    color: _slate800,
                  ),
                ),
                GestureDetector(
                  onTap: () => _toast('Tính năng đang phát triển'),
                  child: const Text(
                    'Sắp xếp',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: _primary,
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          GridView.count(
            crossAxisCount: 4,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 20,
            crossAxisSpacing: 12,
            mainAxisExtent: 86,
            children: [for (final a in d.pinnedApps) _appTile(a), _addTile()],
          ),
        ],
      ),
    );
  }

  Widget _card({required Widget child}) => Container(
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(16),
      border: Border.all(color: const Color(0xFFF1F5F9)),
      boxShadow: const [
        BoxShadow(
          color: Color(0x0D000000),
          blurRadius: 2,
          offset: Offset(0, 1),
        ),
      ],
    ),
    child: child,
  );

  Widget _cardTitle(IconData icon, Color bg, Color fg, String text) => Row(
    children: [
      Container(
        width: 28,
        height: 28,
        decoration: BoxDecoration(color: bg, shape: BoxShape.circle),
        child: Icon(icon, size: 14, color: fg),
      ),
      const SizedBox(width: 8),
      Expanded(
        child: Text(
          text,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: _slate600,
          ),
        ),
      ),
    ],
  );

  Widget _attendanceCard(Attendance a) {
    final done = a.checkedOutAt != null;
    final sub = [
      'Ca ${a.shiftStart}-${a.shiftEnd}',
      a.checkedInAt == null ? 'chưa vào' : 'vào ${a.checkedInAt}',
      if (a.checkedOutAt != null) 'ra ${a.checkedOutAt}',
    ].join(' · ');
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _cardTitle(
            Icons.access_time,
            const Color(0xFFF0FDFA),
            const Color(0xFF0D9488),
            'Chấm công',
          ),
          const SizedBox(height: 12),
          Text(
            _hhmm(_now),
            style: const TextStyle(
              fontSize: 24,
              fontWeight: FontWeight.w700,
              color: _slate800,
            ),
          ),
          Text(
            sub,
            style: const TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w500,
              color: _slate400,
            ),
          ),
          Text(
            a.sitesToday.isEmpty
                ? 'Hôm nay chưa được phân công điểm'
                : 'Điểm: ${a.sitesToday.join(', ')}',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 11, color: _slate400),
          ),
          const Spacer(),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: ElevatedButton.icon(
              onPressed: (done || _checkingIn) ? null : _check,
              style: ElevatedButton.styleFrom(
                backgroundColor: _primary,
                foregroundColor: Colors.white,
                disabledBackgroundColor: _primary.withValues(alpha: 0.5),
                disabledForegroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(
                  vertical: 10,
                  horizontal: 12,
                ),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                ),
                textStyle: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
              icon: _checkingIn
                  ? const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : Icon(
                      a.checkedInAt == null ? Icons.photo_camera : Icons.logout,
                      size: 14,
                    ),
              label: Text(
                done
                    ? 'Đã chấm ra'
                    : (a.checkedInAt == null ? 'Chấm vào' : 'Chấm ra'),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _push(Widget screen) async {
    await Navigator.of(context).push(MaterialPageRoute(builder: (_) => screen));
    if (mounted) _load(silent: true);
  }

  void _openTasks() => _push(TasksScreen(api: widget.api));

  Widget _taskCard(Task? t) {
    return _card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _cardTitle(
            Icons.check_box_outlined,
            const Color(0xFFF0FDFA),
            const Color(0xFF0D9488),
            'Công việc của tôi',
          ),
          const SizedBox(height: 12),
          Text(
            t?.title ?? 'Không có công việc',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w700,
              color: _slate800,
            ),
          ),
          if (t != null)
            Text(
              t.dueDate == null ? 'Không có hạn' : 'Hạn ${fmtDate(t.dueDate!)}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w500,
                color: t.isOverdue ? const Color(0xFFE11D48) : _slate400,
              ),
            ),
          const Spacer(),
          if (t != null) ...[
            const SizedBox(height: 12),
            GestureDetector(
              onTap: () =>
                  _push(TaskDetailScreen(api: widget.api, taskId: t.id)),
              child: Container(
                padding: const EdgeInsets.symmetric(
                  vertical: 10,
                  horizontal: 12,
                ),
                decoration: BoxDecoration(
                  color: const Color(0xFFFAF5FF),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      'Chi tiết',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: Color(0xFF7E22CE),
                      ),
                    ),
                    Icon(
                      Icons.chevron_right,
                      size: 14,
                      color: Color(0xFF7E22CE),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _tile(
    Widget icon,
    String label,
    Color labelColor,
    VoidCallback onTap,
  ) => GestureDetector(
    behavior: HitTestBehavior.opaque,
    onTap: onTap,
    child: Column(
      children: [
        SizedBox(width: 56, height: 56, child: icon),
        const SizedBox(height: 8),
        Text(
          label,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w500,
            color: labelColor,
          ),
        ),
      ],
    ),
  );

  Widget _appTile(PinnedApp a) {
    final m = appMeta[a.id] ?? fallbackMeta;
    final badge = a.id == 'phe-duyet' ? (_data?.pendingApprovalCount ?? 0) : 0;
    final icon = Container(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.bottomLeft,
          end: Alignment.topRight,
          colors: [m.from, m.to],
        ),
        borderRadius: BorderRadius.circular(16),
        boxShadow: const [
          BoxShadow(color: Colors.black26, blurRadius: 4, offset: Offset(0, 2)),
        ],
      ),
      child: Icon(m.icon, color: Colors.white, size: 24),
    );
    return _tile(
      badge == 0
          ? icon
          : Stack(
              clipBehavior: Clip.none,
              children: [
                Positioned.fill(child: icon),
                Positioned(
                  top: -6,
                  right: -6,
                  child: Container(
                    key: const Key('approval-badge'),
                    padding: const EdgeInsets.symmetric(horizontal: 5),
                    constraints: const BoxConstraints(minWidth: 18),
                    height: 18,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: const Color(0xFFE11D48),
                      borderRadius: BorderRadius.circular(9),
                      border: Border.all(color: Colors.white, width: 1.5),
                    ),
                    child: Text(
                      '$badge',
                      style: const TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                        color: Colors.white,
                      ),
                    ),
                  ),
                ),
              ],
            ),
      a.name,
      _slate700,
      () => switch (a.id) {
        'cong-viec' => _openTasks(),
        'phe-duyet' => _push(ApprovalsScreen(api: widget.api)),
        'cham-cong' => _push(AttendanceHistoryScreen(api: widget.api)),
        'cai-dat' => _push(SettingsScreen(api: widget.api)),
        _ => _toast('Mở ứng dụng: ${a.name}'),
      },
    );
  }

  Widget _addTile() => _tile(
    CustomPaint(
      painter: _DashedBorderPainter(),
      child: const Center(
        child: Icon(Icons.add, color: Color(0xFFF43F5E), size: 24),
      ),
    ),
    'Thêm mới',
    _slate400,
    () => _toast('Mở ứng dụng: Thêm ứng dụng'),
  );

  Widget _bottomNav() {
    Widget tab(
      IconData icon,
      String label,
      bool active, {
      VoidCallback? onTap,
    }) => GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: active
          ? null
          : (onTap ?? () => _toast('Tính năng đang phát triển')),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
            decoration: BoxDecoration(
              color: active ? const Color(0xFFFFF1F2) : null,
              borderRadius: BorderRadius.circular(20),
            ),
            child: Icon(icon, size: 22, color: active ? _primary : _slate400),
          ),
          const SizedBox(height: 4),
          Text(
            label,
            style: TextStyle(
              fontSize: 10,
              fontWeight: active ? FontWeight.w600 : FontWeight.w500,
              color: active ? _primary : _slate400,
            ),
          ),
        ],
      ),
    );
    return Container(
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(top: BorderSide(color: Color(0xFFF1F5F9))),
        boxShadow: [BoxShadow(color: Colors.black12, blurRadius: 8)],
      ),
      child: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 24),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceAround,
            children: [
              tab(Icons.home, 'Trang chủ', true),
              tab(Icons.badge_outlined, 'Hồ sơ', false),
              tab(
                Icons.check_box_outlined,
                'Công việc',
                false,
                onTap: _openTasks,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// notifyListeners của ChangeNotifier là protected; lớp con mở ra để gọi từ ngoài.
class _Tick extends ChangeNotifier {
  void tick() => notifyListeners();
}

// Viền đứt bo góc 16, dày 2, #FDA4AF (Border.all của Flutter không hỗ trợ nét đứt).
class _DashedBorderPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = const Color(0xFFFDA4AF)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2;
    final path = Path()
      ..addRRect(
        RRect.fromRectAndRadius(
          Offset.zero & size,
          const Radius.circular(16),
        ).deflate(1),
      );
    for (final m in path.computeMetrics()) {
      for (double d = 0; d < m.length; d += 8) {
        canvas.drawPath(m.extractPath(d, d + 4), paint);
      }
    }
  }

  @override
  bool shouldRepaint(_DashedBorderPainter old) => false;
}

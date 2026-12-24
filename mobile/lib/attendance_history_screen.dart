import 'package:flutter/material.dart';

import 'api.dart';
import 'explanations_screen.dart';
import 'models.dart';
import 'tasks_screen.dart' show fmtDate, taskBadge;

const _slate800 = Color(0xFF1E293B);
const _slate400 = Color(0xFF94A3B8);

class AttendanceHistoryScreen extends StatefulWidget {
  final ApiClient api;
  const AttendanceHistoryScreen({super.key, required this.api});

  @override
  State<AttendanceHistoryScreen> createState() =>
      _AttendanceHistoryScreenState();
}

class _AttendanceHistoryScreenState extends State<AttendanceHistoryScreen> {
  DateTime _month = DateTime(DateTime.now().year, DateTime.now().month);
  List<AttendanceDay>? _days;
  bool _error = false;
  int _gen = 0;

  String get _ym => '${_month.year}-${_month.month.toString().padLeft(2, '0')}';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final gen = ++_gen;
    setState(() {
      _days = null;
      _error = false;
    });
    try {
      final d = await widget.api.fetchMyAttendance(_ym);
      if (mounted && gen == _gen) setState(() => _days = d);
    } catch (_) {
      if (mounted && gen == _gen) setState(() => _error = true);
    }
  }

  void _shift(int months) {
    _month = DateTime(_month.year, _month.month + months);
    _load();
  }

  void _showPhoto(AttendanceLog log) => showDialog<void>(
    context: context,
    builder: (_) => Dialog(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Image.network(
            widget.api.photoUrl(log.id),
            headers: widget.api.authHeaders,
            errorBuilder: (_, _, _) => const Padding(
              padding: EdgeInsets.all(24),
              child: Text('Không tải được ảnh'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(12),
            child: Text(
              '${log.at} · ${log.siteName}${log.distanceM == null ? '' : ' · cách ${log.distanceM} m'}',
            ),
          ),
        ],
      ),
    ),
  );

  Widget _logLine(String label, AttendanceLog? log) => InkWell(
    onTap: log == null || log.explained ? null : () => _showPhoto(log),
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          SizedBox(
            width: 32,
            child: Text(label, style: const TextStyle(color: _slate400)),
          ),
          Expanded(
            child: Text(
              log == null ? '--:--' : '${log.at} · ${log.siteName}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ),
          if (log != null && log.explained)
            taskBadge('Giải trình', const Color(0xFF7C3AED))
          else if (log != null)
            const Icon(Icons.photo_outlined, size: 16, color: _slate400),
        ],
      ),
    ),
  );

  Widget _day(AttendanceDay d) => Card(
    margin: const EdgeInsets.fromLTRB(16, 0, 16, 10),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 6,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                fmtDate(d.date),
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  color: _slate800,
                ),
              ),
              if (d.lateMinutes > 0)
                taskBadge('Muộn ${d.lateMinutes}p', const Color(0xFFD97706)),
              if (d.overtimeMinutes > 0)
                taskBadge(
                  'Tăng ca ${(d.overtimeMinutes / 60).toStringAsFixed(1)}h',
                  const Color(0xFF0D9488),
                ),
            ],
          ),
          const SizedBox(height: 8),
          _logLine('Vào', d.checkIn),
          _logLine('Ra', d.checkOut),
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final days = _days;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Lịch sử chấm công'),
        actions: [
          TextButton.icon(
            onPressed: () async {
              await Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => ExplanationsScreen(api: widget.api),
                ),
              );
              _load(); // giải trình có thể đã được duyệt
            },
            icon: const Icon(Icons.edit_note),
            label: const Text('Giải trình'),
          ),
        ],
      ),
      body: Column(
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              IconButton(
                tooltip: 'Tháng trước',
                icon: const Icon(Icons.chevron_left),
                onPressed: () => _shift(-1),
              ),
              Text(
                'Tháng ${_month.month}/${_month.year}',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
              IconButton(
                tooltip: 'Tháng sau',
                icon: const Icon(Icons.chevron_right),
                onPressed: () => _shift(1),
              ),
            ],
          ),
          Expanded(
            child: _error
                ? Center(
                    child: TextButton(
                      onPressed: _load,
                      child: const Text('Không tải được dữ liệu. Thử lại'),
                    ),
                  )
                : days == null
                ? const Center(child: CircularProgressIndicator())
                : days.isEmpty
                ? const Center(child: Text('Chưa có lượt chấm công nào'))
                : RefreshIndicator(
                    onRefresh: _load,
                    child: ListView(children: days.map(_day).toList()),
                  ),
          ),
        ],
      ),
    );
  }
}

import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import 'api.dart';
import 'models.dart';
import 'tasks_screen.dart' show fmtDate, taskBadge;
import 'toast.dart';

const _slate800 = Color(0xFF1E293B);
const _slate500 = Color(0xFF64748B);
const _brand = Color(0xFFC0064F);

const kindLabels = {
  'in': 'Quên chấm vào',
  'out': 'Quên chấm ra',
  'both': 'Cả ngày',
};
const _status = {
  'pending': ('Chờ duyệt', Color(0xFFD97706)),
  'approved': ('Đã duyệt', Color(0xFF059669)),
  'rejected': ('Từ chối', Color(0xFFE11D48)),
};
const locationLabels = {'office': 'Tại công ty', 'field': 'Ngoài công ty'};
const maxEvidencePhotos = 3;
const explainWindowDays = 7; // khớp EXPLAIN_WINDOW_DAYS ở backend

typedef PickImage = Future<XFile?> Function(ImageSource source);

Future<XFile?> _defaultPick(ImageSource source) => ImagePicker().pickImage(
  source: source,
  imageQuality: 70, // nén về JPEG, giữ mỗi ảnh dưới giới hạn 3 MB của server
  maxWidth: 1600,
);

String _ymd(DateTime d) =>
    '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
String _hhmm(TimeOfDay t) =>
    '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
int _mins(TimeOfDay t) => t.hour * 60 + t.minute;

/// Danh sách giải trình của tôi + nút tạo mới.
class ExplanationsScreen extends StatefulWidget {
  final ApiClient api;
  final PickImage pickImage;
  const ExplanationsScreen({
    super.key,
    required this.api,
    this.pickImage = _defaultPick,
  });

  @override
  State<ExplanationsScreen> createState() => _ExplanationsScreenState();
}

class _ExplanationsScreenState extends State<ExplanationsScreen> {
  List<Explanation>? _items;
  bool _error = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _error = false);
    try {
      final items = await widget.api.fetchMyExplanations();
      if (mounted) setState(() => _items = items);
    } catch (_) {
      if (mounted) setState(() => _error = true);
    }
  }

  Future<void> _create() async {
    final ok = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        builder: (_) =>
            ExplanationFormScreen(api: widget.api, pickImage: widget.pickImage),
      ),
    );
    if (ok == true) _load();
  }

  Widget _card(Explanation x) {
    final (label, color) = _status[x.status] ?? (x.status, _slate500);
    final hours = [
      if (x.checkIn != null) 'Vào ${x.checkIn}',
      if (x.checkOut != null) 'Ra ${x.checkOut}',
    ].join(' · ');
    return Card(
      margin: const EdgeInsets.fromLTRB(16, 0, 16, 10),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '${fmtDate(x.workDate)} · ${kindLabels[x.kind] ?? x.kind}',
                    style: const TextStyle(
                      fontWeight: FontWeight.w700,
                      color: _slate800,
                    ),
                  ),
                ),
                taskBadge(label, color),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              '$hours · ${x.location == 'office' ? 'Tại công ty' : ['Ngoài công ty', ?x.siteName].join(' · ')}',
              style: const TextStyle(color: _slate500, fontSize: 12),
            ),
            const SizedBox(height: 4),
            Text(x.reason),
            Text(
              '${x.photoCount} ảnh bằng chứng',
              style: const TextStyle(color: _slate500, fontSize: 12),
            ),
            if (x.reviewNote != null) ...[
              const SizedBox(height: 4),
              Text(
                'Phản hồi: ${x.reviewNote}',
                style: TextStyle(color: color, fontSize: 12),
              ),
            ],
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Scaffold(
      appBar: AppBar(title: const Text('Giải trình công')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _create,
        backgroundColor: _brand,
        foregroundColor: Colors.white,
        icon: const Icon(Icons.edit_note),
        label: const Text('Tạo giải trình'),
      ),
      body: _error
          ? Center(
              child: TextButton(
                onPressed: _load,
                child: const Text('Không tải được dữ liệu. Thử lại'),
              ),
            )
          : items == null
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(
                padding: const EdgeInsets.only(top: 12, bottom: 96),
                children: [
                  const Padding(
                    padding: EdgeInsets.fromLTRB(16, 0, 16, 12),
                    child: Text(
                      'Quên hoặc hỏng điện thoại nên không chấm được? Gửi giải trình kèm lý do và ảnh làm chứng trong vòng $explainWindowDays ngày để quản lý duyệt.',
                      style: TextStyle(color: _slate500, fontSize: 12),
                    ),
                  ),
                  if (items.isEmpty)
                    const Padding(
                      padding: EdgeInsets.all(32),
                      child: Center(child: Text('Chưa có giải trình nào')),
                    ),
                  ...items.map(_card),
                ],
              ),
            ),
    );
  }
}

/// Form tạo giải trình: ngày, loại, giờ, điểm, lý do, 1–3 ảnh bằng chứng.
class ExplanationFormScreen extends StatefulWidget {
  final ApiClient api;
  final PickImage pickImage;
  final DateTime Function() now;
  const ExplanationFormScreen({
    super.key,
    required this.api,
    this.pickImage = _defaultPick,
    this.now = DateTime.now,
  });

  @override
  State<ExplanationFormScreen> createState() => _ExplanationFormScreenState();
}

class _ExplanationFormScreenState extends State<ExplanationFormScreen> {
  late DateTime _date = DateUtils.dateOnly(widget.now());
  String _kind = 'both';
  TimeOfDay _in = const TimeOfDay(hour: 8, minute: 0);
  TimeOfDay _out = const TimeOfDay(hour: 17, minute: 0);
  int? _siteId;
  String _location = 'office';
  final _reason = TextEditingController();
  final List<Uint8List> _photos = [];
  List<SiteAssignment>? _assignments;
  bool _loadError = false;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _loadSites();
  }

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _loadSites() async {
    setState(() => _loadError = false);
    try {
      final a = await widget.api.fetchMyAssignments();
      if (!mounted) return;
      setState(() => _assignments = a);
      _syncSite();
      // có điểm được giao hôm nay (KTV) thì mặc định ngoài công ty
      if (_sites.isNotEmpty) setState(() => _location = 'field');
    } catch (_) {
      if (mounted) setState(() => _loadError = true);
    }
  }

  /// Điểm được giao trong ngày đang chọn (bỏ trùng theo site).
  List<SiteAssignment> get _sites {
    final seen = <int>{};
    return (_assignments ?? const <SiteAssignment>[])
        .where((a) => a.activeOn(_ymd(_date)) && seen.add(a.siteId))
        .toList();
  }

  void _syncSite() {
    final ids = _sites.map((s) => s.siteId).toList();
    if (!ids.contains(_siteId)) {
      setState(() => _siteId = ids.length == 1 ? ids.first : null);
    }
  }

  Future<void> _pickDate() async {
    final today = DateUtils.dateOnly(widget.now());
    final d = await showDatePicker(
      context: context,
      initialDate: _date,
      firstDate: today.subtract(const Duration(days: explainWindowDays)),
      lastDate: today,
      helpText: 'Ngày cần giải trình',
    );
    if (d == null) return;
    setState(() => _date = d);
    _syncSite();
  }

  Future<void> _pickTime(bool isIn) async {
    final t = await showTimePicker(
      context: context,
      initialTime: isIn ? _in : _out,
      helpText: isIn ? 'Giờ vào' : 'Giờ ra',
    );
    if (t != null) setState(() => isIn ? _in = t : _out = t);
  }

  Future<void> _addPhoto() async {
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.photo_camera_outlined),
              title: const Text('Chụp ảnh'),
              onTap: () => Navigator.pop(ctx, ImageSource.camera),
            ),
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: const Text('Chọn từ thư viện'),
              onTap: () => Navigator.pop(ctx, ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (source == null) return;
    try {
      final f = await widget.pickImage(source);
      if (f == null) return;
      final bytes = await f.readAsBytes();
      if (mounted) setState(() => _photos.add(bytes));
    } catch (_) {
      if (mounted) showToast(context, 'Không lấy được ảnh');
    }
  }

  String? _validate() {
    final today = DateUtils.dateOnly(widget.now());
    final now = TimeOfDay.fromDateTime(widget.now());
    final usesIn = _kind != 'out', usesOut = _kind != 'in';
    if (usesIn && usesOut && _mins(_out) <= _mins(_in)) {
      return 'Giờ ra phải sau giờ vào';
    }
    if (_date == today &&
        ((usesIn && _mins(_in) > _mins(now)) ||
            (usesOut && _mins(_out) > _mins(now)))) {
      return 'Giờ khai không được ở tương lai';
    }
    if (_reason.text.trim().length < 5) {
      return 'Nhập lý do (ít nhất 5 ký tự)';
    }
    if (_location == 'field' && _photos.isEmpty) {
      return 'Làm việc ngoài công ty phải có ít nhất 1 ảnh bằng chứng';
    }
    return null;
  }

  Future<void> _submit() async {
    final err = _validate();
    if (err != null) return showToast(context, err);
    setState(() => _saving = true);
    try {
      await widget.api.createExplanation({
        'work_date': _ymd(_date),
        'kind': _kind,
        if (_kind != 'out') 'check_in': _hhmm(_in),
        if (_kind != 'in') 'check_out': _hhmm(_out),
        'location': _location,
        if (_location == 'field' && _siteId != null) 'site_id': _siteId,
        'reason': _reason.text.trim(),
        // tại công ty: không gửi ảnh
        'photos': _location == 'field'
            ? _photos.map(base64Encode).toList()
            : <String>[],
      });
      if (!mounted) return;
      showToast(context, 'Đã gửi giải trình, chờ quản lý duyệt');
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) {
        setState(() => _saving = false);
        toastError(context, e);
      }
    }
  }

  Widget _section(String label, Widget child) => Padding(
    padding: const EdgeInsets.only(bottom: 16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: const TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: _slate500,
          ),
        ),
        const SizedBox(height: 6),
        child,
      ],
    ),
  );

  Widget _box({required Widget child, VoidCallback? onTap, Key? key}) =>
      InkWell(
        key: key,
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          decoration: BoxDecoration(
            border: Border.all(color: const Color(0xFFE2E8F0)),
            borderRadius: BorderRadius.circular(12),
          ),
          child: child,
        ),
      );

  Widget _timeBox(bool isIn) => Expanded(
    child: _box(
      key: Key(isIn ? 'time-in' : 'time-out'),
      onTap: () => _pickTime(isIn),
      child: Row(
        children: [
          Expanded(
            child: Text.rich(
              TextSpan(
                children: [
                  TextSpan(
                    text: isIn ? 'Vào ' : 'Ra ',
                    style: const TextStyle(color: _slate500),
                  ),
                  TextSpan(
                    text: _hhmm(isIn ? _in : _out),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                ],
              ),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ),
          const Icon(Icons.access_time, size: 18, color: _slate500),
        ],
      ),
    ),
  );

  Widget _photoTile(int i) => Stack(
    children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(10),
        child: Image.memory(
          _photos[i],
          width: 88,
          height: 88,
          fit: BoxFit.cover,
          errorBuilder: (_, _, _) => Container(
            width: 88,
            height: 88,
            color: const Color(0xFFF1F5F9),
            child: const Icon(Icons.image_outlined, color: _slate500),
          ),
        ),
      ),
      Positioned(
        top: 2,
        right: 2,
        child: InkWell(
          onTap: () => setState(() => _photos.removeAt(i)),
          child: const CircleAvatar(
            radius: 11,
            backgroundColor: Colors.black54,
            child: Icon(Icons.close, size: 14, color: Colors.white),
          ),
        ),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final sites = _sites;
    return Scaffold(
      appBar: AppBar(title: const Text('Tạo giải trình')),
      body: _loadError
          ? Center(
              child: TextButton(
                onPressed: _loadSites,
                child: const Text('Không tải được điểm làm việc. Thử lại'),
              ),
            )
          : _assignments == null
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                _section(
                  'Ngày cần giải trình',
                  _box(
                    key: const Key('date'),
                    onTap: _pickDate,
                    child: Row(
                      children: [
                        Text(
                          fmtDate(_ymd(_date)),
                          style: const TextStyle(fontWeight: FontWeight.w700),
                        ),
                        const Spacer(),
                        const Icon(
                          Icons.calendar_today,
                          size: 18,
                          color: _slate500,
                        ),
                      ],
                    ),
                  ),
                ),
                _section(
                  'Loại giải trình',
                  SegmentedButton<String>(
                    segments: [
                      for (final e in kindLabels.entries)
                        ButtonSegment(
                          value: e.key,
                          label: Text(
                            e.value,
                            style: const TextStyle(fontSize: 12),
                          ),
                        ),
                    ],
                    selected: {_kind},
                    showSelectedIcon: false,
                    onSelectionChanged: (s) => setState(() => _kind = s.first),
                  ),
                ),
                _section(
                  'Giờ làm thực tế',
                  Row(
                    children: [
                      if (_kind != 'out') _timeBox(true),
                      if (_kind == 'both') const SizedBox(width: 10),
                      if (_kind != 'in') _timeBox(false),
                    ],
                  ),
                ),
                _section(
                  'Nơi làm việc',
                  SegmentedButton<String>(
                    key: const Key('location'),
                    segments: [
                      for (final e in locationLabels.entries)
                        ButtonSegment(value: e.key, label: Text(e.value)),
                    ],
                    selected: {_location},
                    showSelectedIcon: false,
                    onSelectionChanged: (v) =>
                        setState(() => _location = v.first),
                  ),
                ),
                if (_location == 'field' && sites.isNotEmpty)
                  _section(
                    'Điểm làm việc được giao',
                    DropdownButtonFormField<int>(
                      key: const Key('site'),
                      initialValue: _siteId,
                      isExpanded: true,
                      hint: const Text('Chọn điểm (nếu có)'),
                      decoration: const InputDecoration(
                        border: OutlineInputBorder(),
                      ),
                      items: [
                        for (final s in sites)
                          DropdownMenuItem(
                            value: s.siteId,
                            child: Text(
                              s.siteName,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (v) => setState(() => _siteId = v),
                    ),
                  ),
                _section(
                  'Lý do',
                  TextField(
                    key: const Key('reason'),
                    controller: _reason,
                    maxLines: 3,
                    maxLength: 1000,
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                      hintText:
                          'VD: Điện thoại hỏng màn hình, không mở được app',
                    ),
                  ),
                ),
                if (_location == 'field') ...[
                  _section(
                    'Ảnh bằng chứng (bắt buộc) · ${_photos.length}/$maxEvidencePhotos',
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (var i = 0; i < _photos.length; i++) _photoTile(i),
                        if (_photos.length < maxEvidencePhotos)
                          InkWell(
                            key: const Key('add-photo'),
                            onTap: _addPhoto,
                            borderRadius: BorderRadius.circular(10),
                            child: Container(
                              width: 88,
                              height: 88,
                              decoration: BoxDecoration(
                                border: Border.all(
                                  color: const Color(0xFFCBD5E1),
                                ),
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: const Column(
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  Icon(
                                    Icons.add_a_photo_outlined,
                                    color: _slate500,
                                  ),
                                  SizedBox(height: 4),
                                  Text(
                                    'Thêm ảnh',
                                    style: TextStyle(
                                      fontSize: 11,
                                      color: _slate500,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                  const Text(
                    'Ảnh chụp tại công trình/nơi làm việc hôm đó, ảnh đồng nghiệp chụp, biên bản... để quản lý xác minh.',
                    style: TextStyle(color: _slate500, fontSize: 12),
                  ),
                ],
                const SizedBox(height: 20),
                FilledButton(
                  key: const Key('submit'),
                  onPressed: _saving ? null : _submit,
                  style: FilledButton.styleFrom(
                    backgroundColor: _brand,
                    minimumSize: const Size.fromHeight(48),
                  ),
                  child: _saving
                      ? const SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : const Text('Gửi giải trình'),
                ),
              ],
            ),
    );
  }
}

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:superapp/api.dart';
import 'package:superapp/attendance_capture.dart';
import 'package:superapp/dashboard_screen.dart';

const _ids = {
  'cong-viec': 'Công việc',
  'de-xuat': 'Đề xuất',
  'phe-duyet': 'Phê duyệt',
  'tuyen-dung': 'Tuyển dụng',
  'hanh-chinh': 'Hành chính',
  'cham-cong': 'Chấm công',
  'ho-so': 'Hồ sơ',
  'tinh-luong': 'Tính lương & phúc lợi',
  'bao-cao': 'Báo cáo',
  'kho': 'Kho',
  'cai-dat': 'Cài đặt',
};

http.Response _json(Object body, [int status = 200]) => http.Response.bytes(
  utf8.encode(jsonEncode(body)),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

Map<String, dynamic> _task(int id, {bool canEdit = false}) => {
  'id': id,
  'title': 'Việc $id',
  'description': null,
  'status': 'todo',
  'priority': 'medium',
  'due_date': '2026-10-30',
  'is_overdue': false,
  'can_edit': canEdit,
  'assigner': {'id': 'u2', 'full_name': 'Trần Thị B', 'avatar_url': null},
  'assignee': {'id': 'u1', 'full_name': 'Nguyễn Văn A', 'avatar_url': null},
  'created_at': '2026-10-27T08:00:00+07:00',
  'updated_at': '2026-10-27T08:00:00+07:00',
};

Map<String, dynamic> _att({String? inAt, String? outAt}) => {
  'shift_start': '08:00',
  'shift_end': '17:00',
  'checked_in_at': inAt,
  'checked_out_at': outAt,
  'sites_today': ['Công trình A'],
};

Map<String, dynamic> _log(int id, String at) => {
  'id': id,
  'at': at,
  'site_name': 'Công trình A',
  'distance_m': 12,
};

const _proof = {
  'lat': 10.0,
  'lng': 106.0,
  'accuracy_m': 5.0,
  'is_mocked': false,
  'photo': '/9j/',
  'device': 'test',
  'device_id': 'phone-aaaaaaaaaaaaaaaa',
};

Map<String, dynamic> _dash({
  bool events = true,
  bool myTask = false,
  int pending = 0,
  Map<String, dynamic>? attendance,
}) => {
  'user': {'id': 'u1', 'full_name': 'Nguyễn Văn A', 'avatar_url': null},
  'attendance': attendance ?? _att(),
  'events_today': events
      ? [
          {
            'id': 'e2',
            'title': 'Họp giao ban tuần',
            'start_time': '15:30',
            'end_time': '16:30',
            'location': 'Phòng A1',
          },
        ]
      : [],
  'pinned_apps': [
    for (final e in _ids.entries) {'id': e.key, 'name': e.value},
  ],
  'notifications': {'unread_count': 3},
  'my_task': myTask ? _task(7) : null,
  'pending_approval_count': pending,
};

Future<ApiClient> _pump(
  WidgetTester t,
  MockClientHandler h, {
  VoidCallback? onLogout,
  VoidCallback? onUnauthorized,
  CaptureProof? capture,
}) async {
  await t.binding.setSurfaceSize(const Size(400, 900));
  addTearDown(() => t.binding.setSurfaceSize(null));
  final api = ApiClient(client: MockClient(h), baseUrl: 'http://x')
    ..token = 't'
    ..onUnauthorized = onUnauthorized;
  await t.pumpWidget(
    MaterialApp(
      home: DashboardScreen(
        api: api,
        onLogout: onLogout ?? () {},
        capture: capture ?? () async => _proof,
      ),
    ),
  );
  await t.pump();
  await t.pump();
  return api;
}

void main() {
  setUpAll(() => GoogleFonts.config.allowRuntimeFetching = false);

  testWidgets('render tên và 12 ô', (t) async {
    await _pump(t, (_) async => _json(_dash()));
    expect(find.text('Nguyễn Văn A'), findsOneWidget);
    expect(
      find.descendant(
        of: find.byType(GridView),
        matching: find.byType(GestureDetector),
      ),
      findsNWidgets(12),
    );
    expect(find.text('Thêm mới'), findsOneWidget);
  });

  testWidgets('badge Phê duyệt hiện số khi count = 3', (t) async {
    await _pump(t, (_) async => _json(_dash(pending: 3)));
    expect(
      find.descendant(
        of: find.byKey(const Key('approval-badge')),
        matching: find.text('3'),
      ),
      findsOneWidget,
    );
  });

  testWidgets('count = 0 không có badge', (t) async {
    await _pump(t, (_) async => _json(_dash()));
    expect(find.byKey(const Key('approval-badge')), findsNothing);
  });

  testWidgets('bấm Phê duyệt gọi GET /api/approvals', (t) async {
    final paths = <String>[];
    await _pump(t, (r) async {
      paths.add(r.url.path);
      return r.url.path == '/api/approvals'
          ? _json({'items': [], 'next_cursor': null})
          : _json(_dash());
    });
    await t.tap(find.text('Phê duyệt'));
    await t.pump();
    await t.pump();
    expect(paths, contains('/api/approvals'));
    expect(find.text('Chưa có yêu cầu'), findsOneWidget);
  });

  testWidgets('bấm Cài đặt mở màn có Cấu hình phê duyệt', (t) async {
    await _pump(t, (_) async => _json(_dash()));
    await t.tap(find.text('Cài đặt'));
    await t.pumpAndSettle();
    expect(find.text('Cấu hình phê duyệt'), findsOneWidget);
  });

  testWidgets('Chấm vào gửi ảnh + GPS rồi chuyển thành Chấm ra', (t) async {
    Map<String, dynamic>? sent;
    var checkedIn = false;
    await _pump(t, (r) async {
      if (r.method == 'POST' && r.url.path == '/api/attendance/check-in') {
        sent = jsonDecode(r.body) as Map<String, dynamic>;
        checkedIn = true;
        return _json({
          'date': '2026-01-10',
          'employee': {'id': 'u1', 'full_name': 'A', 'avatar_url': null},
          'check_in': _log(1, '08:05'),
          'check_out': null,
          'late_minutes': 5,
          'overtime_minutes': 0,
        });
      }
      return _json(_dash(attendance: _att(inAt: checkedIn ? '08:05' : null)));
    });
    expect(find.text('Điểm: Công trình A'), findsOneWidget);
    await t.tap(find.text('Chấm vào'));
    await t.pump();
    await t.pump();
    await t.pump();
    expect(sent?['photo'], '/9j/');
    expect(sent?['lat'], 10.0);
    expect(find.text('Chấm ra'), findsOneWidget);
    expect(find.text('Chấm vào lúc 08:05 tại Công trình A'), findsOneWidget);
    await t.pump(const Duration(seconds: 3));
  });

  testWidgets('đã chấm ra thì nút bị khoá', (t) async {
    await _pump(
      t,
      (_) async => _json(
        _dash(
          attendance: _att(inAt: '08:00', outAt: '17:30'),
        ),
      ),
    );
    expect(find.text('Đã chấm ra'), findsOneWidget);
    expect(find.textContaining('ra 17:30'), findsOneWidget);
  });

  testWidgets('huỷ chụp ảnh thì không gửi gì', (t) async {
    var posted = false;
    await _pump(t, (r) async {
      if (r.method == 'POST') posted = true;
      return _json(_dash());
    }, capture: () async => null);
    await t.tap(find.text('Chấm vào'));
    await t.pump();
    await t.pump();
    expect(posted, isFalse);
    expect(find.text('Chấm vào'), findsOneWidget);
  });

  testWidgets('lỗi quyền vị trí hiện thông báo', (t) async {
    await _pump(
      t,
      (_) async => _json(_dash()),
      capture: () async =>
          throw CaptureException('Hãy bật định vị (GPS) để chấm công'),
    );
    await t.tap(find.text('Chấm vào'));
    await t.pump();
    await t.pump();
    expect(find.text('Hãy bật định vị (GPS) để chấm công'), findsOneWidget);
    await t.pump(const Duration(seconds: 3));
  });

  for (final status in [409, 422]) {
    testWidgets('$status hiện detail của server', (t) async {
      await _pump(
        t,
        (r) async => r.method == 'POST'
            ? _json({'detail': 'Bạn đang cách Công trình A 350 m'}, status)
            : _json(_dash()),
      );
      await t.tap(find.text('Chấm vào'));
      await t.pump();
      await t.pump();
      expect(find.text('Bạn đang cách Công trình A 350 m'), findsOneWidget);
      await t.pump(const Duration(seconds: 3));
    });
  }

  testWidgets('bấm Chấm công mở lịch sử tháng', (t) async {
    final paths = <String>[];
    await _pump(t, (r) async {
      paths.add(r.url.toString());
      return r.url.path == '/api/attendance/me'
          ? _json([
              {
                'date': '2026-01-10',
                'employee': {'id': 'u1', 'full_name': 'A', 'avatar_url': null},
                'check_in': _log(1, '08:20'),
                'check_out': _log(2, '18:30'),
                'late_minutes': 20,
                'overtime_minutes': 90,
              },
            ])
          : _json(_dash());
    });
    await t.tap(find.text('Chấm công').last);
    await t.pumpAndSettle();
    expect(paths.any((p) => p.contains('/api/attendance/me?month=')), isTrue);
    expect(find.text('Lịch sử chấm công'), findsOneWidget);
    expect(find.text('Muộn 20p'), findsOneWidget);
    expect(find.text('Tăng ca 1.5h'), findsOneWidget);
    expect(find.text('10/01/2026'), findsOneWidget);
  });

  testWidgets('my_task null', (t) async {
    await _pump(t, (_) async => _json(_dash()));
    expect(find.text('Không có công việc'), findsOneWidget);
    expect(find.text('Chi tiết'), findsNothing);
  });

  testWidgets('my_task có giá trị, bấm Chi tiết gọi GET /api/tasks/7', (
    t,
  ) async {
    final paths = <String>[];
    await _pump(t, (r) async {
      paths.add(r.url.path);
      return r.url.path == '/api/tasks/7'
          ? _json(_task(7))
          : _json(_dash(myTask: true));
    });
    expect(find.text('Việc 7'), findsOneWidget);
    expect(find.text('Hạn 30/10/2026'), findsOneWidget);
    await t.tap(find.text('Chi tiết'));
    await t.pump();
    await t.pump();
    expect(paths, contains('/api/tasks/7'));
  });

  testWidgets('GET lỗi hiện Thử lại', (t) async {
    await _pump(t, (_) async => _json({'detail': 'x'}, 500));
    expect(find.text('Không tải được dữ liệu'), findsOneWidget);
    expect(find.text('Thử lại'), findsOneWidget);
  });

  testWidgets('gửi header Bearer', (t) async {
    String? auth;
    await _pump(t, (r) async {
      auth = r.headers['Authorization'];
      return _json(_dash());
    });
    expect(auth, 'Bearer t');
  });

  testWidgets('GET 401 xoá token, gọi onUnauthorized, không hiện Thử lại', (
    t,
  ) async {
    var called = 0;
    final api = await _pump(
      t,
      (_) async => _json({'detail': 'x'}, 401),
      onUnauthorized: () => called++,
    );
    expect(api.token, isNull);
    expect(called, 1);
    expect(find.text('Thử lại'), findsNothing);
  });

  for (final fail in [false, true]) {
    testWidgets('Đăng xuất (logout lỗi: $fail)', (t) async {
      var posted = false;
      var out = 0;
      final api = await _pump(t, (r) async {
        if (r.url.path == '/api/auth/logout') {
          posted = true;
          if (fail) throw Exception('net');
          return http.Response('', 204);
        }
        return _json(_dash());
      }, onLogout: () => out++);
      await t.tap(find.bySemanticsLabel('Đăng xuất'));
      await t.pump();
      await t.pump();
      expect(posted, isTrue);
      expect(api.token, isNull);
      expect(out, 1);
    });
  }
}

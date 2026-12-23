import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:image_picker/image_picker.dart';
import 'package:superapp/api.dart';
import 'package:superapp/explanations_screen.dart';

http.Response _json(Object body, [int status = 200]) => http.Response.bytes(
  utf8.encode(jsonEncode(body)),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

final _jpeg = Uint8List.fromList([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3]);

Map<String, dynamic> _assign(int siteId, String name, String from) => {
  'id': siteId,
  'employee': {'id': 'u1', 'full_name': 'A', 'avatar_url': null},
  'site_id': siteId,
  'site_name': name,
  'date_from': from,
  'date_to': null,
};

Map<String, dynamic> _ex(int id, String status, {String? note}) => {
  'id': id,
  'employee': {'id': 'u1', 'full_name': 'A', 'avatar_url': null},
  'work_date': '2026-12-20',
  'kind': 'both',
  'check_in': '08:10',
  'check_out': '17:20',
  'site_id': 1,
  'site_name': 'Công trình A',
  'reason': 'Điện thoại hỏng',
  'photo_count': 2,
  'status': status,
  'review_note': note,
  'reviewer_name': null,
  'reviewed_at': null,
  'created_at': '2026-12-21T09:00:00+07:00',
};

Future<void> _scrollTo(WidgetTester t, Key k) => t.scrollUntilVisible(
  find.byKey(k),
  200,
  scrollable: find.byType(Scrollable).first,
);

void main() {
  setUpAll(() => GoogleFonts.config.allowRuntimeFetching = false);

  testWidgets('danh sách giải trình của tôi: trạng thái và phản hồi', (
    t,
  ) async {
    final urls = <String>[];
    final api = ApiClient(
      client: MockClient((r) async {
        urls.add(r.url.toString());
        return _json([_ex(1, 'pending'), _ex(2, 'rejected', note: 'Ảnh mờ')]);
      }),
      baseUrl: 'http://x',
    )..token = 't';
    await t.pumpWidget(MaterialApp(home: ExplanationsScreen(api: api)));
    await t.pumpAndSettle();
    expect(urls.single, contains('mine=true'));
    expect(find.text('Chờ duyệt'), findsOneWidget);
    expect(find.text('Từ chối'), findsOneWidget);
    expect(find.text('Phản hồi: Ảnh mờ'), findsOneWidget);
    expect(find.text('Tạo giải trình'), findsOneWidget);
  });

  testWidgets('form: bắt buộc ảnh, gửi đúng dữ liệu', (t) async {
    t.view.physicalSize = const Size(1080, 2400);
    t.view.devicePixelRatio = 3;
    addTearDown(t.view.reset);
    Map<String, dynamic>? posted;
    final api = ApiClient(
      client: MockClient((r) async {
        if (r.method == 'POST') {
          posted = jsonDecode(r.body) as Map<String, dynamic>;
          return _json(_ex(9, 'pending'), 201);
        }
        // phân công còn hiệu lực + 1 phân công tương lai (không được hiện)
        return _json([
          _assign(1, 'Công trình A', '2026-12-01'),
          _assign(2, 'Công trình B', '2027-01-01'),
        ]);
      }),
      baseUrl: 'http://x',
    )..token = 't';
    await t.pumpWidget(
      MaterialApp(
        home: ExplanationFormScreen(
          api: api,
          now: () => DateTime(2026, 12, 23, 18, 0),
          pickImage: (_) async =>
              XFile.fromData(_jpeg, name: 'a.jpg', mimeType: 'image/jpeg'),
        ),
      ),
    );
    await t.pumpAndSettle();
    expect(
      find.text('Công trình A'),
      findsOneWidget,
    ); // chỉ 1 điểm hợp lệ nên tự chọn
    expect(find.text('Công trình B'), findsNothing);

    await t.enterText(
      find.byKey(const Key('reason')),
      'Điện thoại hỏng màn hình',
    );
    await _scrollTo(t, const Key('submit'));
    await t.tap(find.byKey(const Key('submit')));
    await t.pump();
    expect(
      find.text('Làm việc ngoài công ty phải có ít nhất 1 ảnh bằng chứng'),
      findsOneWidget,
    );
    expect(posted, isNull);
    await t.pump(const Duration(seconds: 3));

    await _scrollTo(t, const Key('add-photo'));
    await t.tap(find.byKey(const Key('add-photo')));
    await t.pumpAndSettle();
    await t.tap(find.text('Chọn từ thư viện'));
    await t.pumpAndSettle();
    expect(
      find.textContaining('Ảnh bằng chứng (bắt buộc) · 1/3'),
      findsOneWidget,
    );

    await _scrollTo(t, const Key('submit'));
    await t.tap(find.byKey(const Key('submit')));
    await t.pumpAndSettle();
    expect(posted, {
      'work_date': '2026-12-23',
      'kind': 'both',
      'check_in': '08:00',
      'check_out': '17:00',
      'location': 'field',
      'site_id': 1,
      'reason': 'Điện thoại hỏng màn hình',
      'photos': [base64Encode(_jpeg)],
    });
    await t.pump(const Duration(seconds: 3));
  });

  testWidgets(
    'form: nhân viên văn phòng (không có điểm) mặc định tại công ty, không cần ảnh; quên chấm ra chỉ gửi giờ ra',
    (t) async {
      t.view.physicalSize = const Size(1080, 2400);
      t.view.devicePixelRatio = 3;
      addTearDown(t.view.reset);
      Map<String, dynamic>? posted;
      final api = ApiClient(
        client: MockClient((r) async {
          if (r.method == 'POST') {
            posted = jsonDecode(r.body) as Map<String, dynamic>;
            return _json(_ex(9, 'pending'), 201);
          }
          return _json(<Object>[]);
        }),
        baseUrl: 'http://x',
      )..token = 't';
      await t.pumpWidget(
        MaterialApp(
          home: ExplanationFormScreen(
            api: api,
            now: () => DateTime(2026, 12, 23, 18, 0),
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(find.text('Điểm làm việc được giao'), findsNothing);
      expect(
        find.byKey(const Key('add-photo')),
        findsNothing,
      ); // tại công ty: ẩn ảnh
      await t.tap(find.text('Quên chấm ra'));
      await t.pumpAndSettle();
      expect(find.byKey(const Key('time-in')), findsNothing);
      expect(find.byKey(const Key('time-out')), findsOneWidget);
      await t.enterText(
        find.byKey(const Key('reason')),
        'Quên chấm công lúc về',
      );

      // chuyển sang ngoài công ty thì bắt buộc ảnh
      await t.tap(find.text('Ngoài công ty'));
      await t.pumpAndSettle();
      await _scrollTo(t, const Key('submit'));
      await t.tap(find.byKey(const Key('submit')));
      await t.pump();
      expect(posted, isNull);
      await t.pump(const Duration(seconds: 3));

      await t.dragUntilVisible(
        find.text('Tại công ty'),
        find.byType(Scrollable).first,
        const Offset(0, 200),
      );
      await t.tap(find.text('Tại công ty'));
      await t.pumpAndSettle();
      await _scrollTo(t, const Key('submit'));
      await t.tap(find.byKey(const Key('submit')));
      await t.pumpAndSettle();
      expect(posted, {
        'work_date': '2026-12-23',
        'kind': 'out',
        'check_out': '17:00',
        'location': 'office',
        'reason': 'Quên chấm công lúc về',
        'photos': <String>[],
      });
      await t.pump(const Duration(seconds: 3));
    },
  );
}

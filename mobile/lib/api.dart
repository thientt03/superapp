import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';

class ApiException implements Exception {
  final int status;
  final String detail;
  ApiException(this.status, this.detail);
  @override
  String toString() => 'ApiException($status): $detail';
}

class ApiClient {
  // Android emulator cần: --dart-define=API_BASE_URL=http://10.0.2.2:8000
  static const String _defaultBase = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://localhost:8000',
  );

  final http.Client _client;
  final String baseUrl;

  ApiClient({http.Client? client, String? baseUrl})
    : _client = client ?? http.Client(),
      baseUrl = baseUrl ?? _defaultBase;

  // shortcut: token chỉ trong bộ nhớ, mở lại app phải đăng nhập lại; dùng flutter_secure_storage nếu cần nhớ phiên
  String? token;
  void Function()? onUnauthorized;

  Future<dynamic> _send(
    Future<http.Response> Function(Map<String, String> headers) call, {
    bool notify = true,
    Duration timeout = const Duration(seconds: 10),
  }) async {
    final sent = token;
    final res = await call({if (sent != null) 'Authorization': 'Bearer $sent'})
        .timeout(timeout);
    dynamic body;
    try {
      body = jsonDecode(utf8.decode(res.bodyBytes));
    } catch (_) {
      body = null;
    }
    if (res.statusCode < 200 || res.statusCode >= 300) {
      // 401 của request không kèm token (login) không đụng tới phiên
      if (res.statusCode == 401 && sent != null) {
        token = null;
        if (notify) onUnauthorized?.call();
      }
      final d = body is Map ? body['detail'] : null;
      throw ApiException(res.statusCode, d is String ? d : '');
    }
    return body;
  }

  Uri _u(String path) => Uri.parse('$baseUrl$path');

  Future<Dashboard> fetchDashboard() async => Dashboard.fromJson(
    (await _send((h) => _client.get(_u('/api/dashboard'), headers: h)))
        as Map<String, dynamic>,
  );

  /// kind: 'in' hoặc 'out'; proof là ảnh + GPS từ captureProof().
  Future<AttendanceDay> checkAttendance(
    String kind,
    Map<String, dynamic> proof,
  ) async => AttendanceDay.fromJson(
    (await _send(
      (h) => _client.post(
        _u(
          kind == 'in'
              ? '/api/attendance/check-in'
              : '/api/attendance/check-out',
        ),
        headers: {...h, 'Content-Type': 'application/json'},
        body: jsonEncode(proof),
      ),
      timeout: const Duration(seconds: 60), // ảnh ~0.5 MB trên mạng 3G/4G yếu
    )) as Map<String, dynamic>,
  );

  Future<List<AttendanceDay>> fetchMyAttendance(String month) async =>
      ((await _send(
            (h) => _client.get(
              _u('/api/attendance/me')
                  .replace(queryParameters: {'month': month}),
              headers: h,
            ),
          )) as List)
          .map((e) => AttendanceDay.fromJson(e as Map<String, dynamic>))
          .toList();

  String photoUrl(int logId) => '$baseUrl/api/attendance/photos/$logId';
  String explanationPhotoUrl(int id, int idx) =>
      '$baseUrl/api/attendance/explanations/$id/photos/$idx';

  Future<List<SiteAssignment>> fetchMyAssignments() async =>
      ((await _send(
            (h) => _client.get(
              _u('/api/site-assignments')
                  .replace(queryParameters: {'mine': 'true'}),
              headers: h,
            ),
          )) as List)
          .map((e) => SiteAssignment.fromJson(e as Map<String, dynamic>))
          .toList();

  Future<List<Explanation>> fetchMyExplanations() async =>
      ((await _send(
            (h) => _client.get(
              _u('/api/attendance/explanations')
                  .replace(queryParameters: {'mine': 'true'}),
              headers: h,
            ),
          )) as List)
          .map((e) => Explanation.fromJson(e as Map<String, dynamic>))
          .toList();

  Future<Explanation> createExplanation(Map<String, dynamic> body) async =>
      Explanation.fromJson(
        (await _send(
          (h) => _client.post(
            _u('/api/attendance/explanations'),
            headers: {...h, 'Content-Type': 'application/json'},
            body: jsonEncode(body),
          ),
          timeout: const Duration(seconds: 90), // tối đa 3 ảnh
        )) as Map<String, dynamic>,
      );
  Map<String, String> get authHeaders => {
    if (token != null) 'Authorization': 'Bearer $token',
  };

  Future<void> login(String username, String password) async {
    final b = await _send(
      (h) => _client.post(
        _u('/api/auth/login'),
        headers: {...h, 'Content-Type': 'application/json'},
        body: jsonEncode({'username': username, 'password': password}),
      ),
    );
    token = (b as Map<String, dynamic>)['access_token'] as String;
  }

  Future<List<Employee>> fetchEmployees() async => ((await _send(
    (h) => _client.get(_u('/api/employees'), headers: h),
  )) as List).map((e) => Employee.fromJson(e as Map<String, dynamic>)).toList();

  Future<TaskPage> fetchTasks({
    String scope = 'assigned_to_me',
    String? status,
    String? cursor,
    int limit = 20,
  }) async {
    final uri = _u('/api/tasks').replace(
      queryParameters: {
        'scope': scope,
        'status': ?status,
        'cursor': ?cursor,
        'limit': '$limit',
      },
    );
    return TaskPage.fromJson(
      (await _send((h) => _client.get(uri, headers: h)))
          as Map<String, dynamic>,
    );
  }

  Future<Task> fetchTask(int id) async => Task.fromJson(
    (await _send((h) => _client.get(_u('/api/tasks/$id'), headers: h)))
        as Map<String, dynamic>,
  );

  Future<Task> createTask(Map<String, dynamic> body) async => Task.fromJson(
    (await _send(
      (h) => _client.post(
        _u('/api/tasks'),
        headers: {...h, 'Content-Type': 'application/json'},
        body: jsonEncode(body),
      ),
    )) as Map<String, dynamic>,
  );

  Future<Task> updateTask(int id, Map<String, dynamic> body) async =>
      Task.fromJson(
        (await _send(
          (h) => _client.patch(
            _u('/api/tasks/$id'),
            headers: {...h, 'Content-Type': 'application/json'},
            body: jsonEncode(body),
          ),
        )) as Map<String, dynamic>,
      );

  Future<void> deleteTask(int id) =>
      _send((h) => _client.delete(_u('/api/tasks/$id'), headers: h));

  Future<ApprovalPage> fetchApprovals({
    String scope = 'to_approve',
    String? status,
    String? cursor,
    int limit = 20,
  }) async {
    final uri = _u('/api/approvals').replace(
      queryParameters: {
        'scope': scope,
        'status': ?status,
        'cursor': ?cursor,
        'limit': '$limit',
      },
    );
    return ApprovalPage.fromJson(
      (await _send((h) => _client.get(uri, headers: h)))
          as Map<String, dynamic>,
    );
  }

  Future<ApprovalRequest> fetchApproval(int id) async =>
      ApprovalRequest.fromJson(
        (await _send((h) => _client.get(_u('/api/approvals/$id'), headers: h)))
            as Map<String, dynamic>,
      );

  Future<ApprovalRequest> _postApproval(String path, Object? body) async =>
      ApprovalRequest.fromJson(
        (await _send(
          (h) => _client.post(
            _u(path),
            headers: {...h, 'Content-Type': 'application/json'},
            body: body == null ? null : jsonEncode(body),
          ),
        )) as Map<String, dynamic>,
      );

  Future<ApprovalRequest> createApproval(Map<String, dynamic> body) =>
      _postApproval('/api/approvals', body);

  Future<ApprovalRequest> approveApproval(int id, {String? comment}) =>
      _postApproval('/api/approvals/$id/approve', {'comment': ?comment});

  Future<ApprovalRequest> rejectApproval(int id, String comment) =>
      _postApproval('/api/approvals/$id/reject', {'comment': comment});

  Future<ApprovalRequest> cancelApproval(int id) =>
      _postApproval('/api/approvals/$id/cancel', null);

  Future<ApprovalTypes> fetchApprovalTypes() async => ApprovalTypes.fromJson(
    (await _send((h) => _client.get(_u('/api/approval-types'), headers: h)))
        as Map<String, dynamic>,
  );

  Future<ApprovalType> updateApprovalFlow(
    String code,
    List<String> approverIds,
  ) async => ApprovalType.fromJson(
    (await _send(
      (h) => _client.put(
        _u('/api/approval-types/$code/steps'),
        headers: {...h, 'Content-Type': 'application/json'},
        body: jsonEncode({'approver_ids': approverIds}),
      ),
    )) as Map<String, dynamic>,
  );

  Future<void> logout() async {
    try {
      await _send(
        (h) => _client.post(_u('/api/auth/logout'), headers: h),
        notify: false,
      );
    } catch (_) {}
    token = null;
  }
}

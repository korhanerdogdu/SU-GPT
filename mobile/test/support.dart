import 'dart:async';
import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// A fake adviSU backend. Records every request so tests can assert on what was sent.
class FakeBackend {
  final List<http.Request> requests = [];
  bool rejectLogin = false;
  bool createAccount = false;
  int askStatus = 200;
  int usageRemaining = 199;

  /// False: the profile has no program or entry term yet (the chat shows onboarding). A
  /// successful `PUT /profile` completes it.
  bool profileComplete = true;
  bool failCurricula = false;
  bool failProfileSave = false;
  int transcriptStatus = 200;

  /// `/ask/stream` pipeline progress, replayed before `metadata` as `status` events:
  /// `(stage, state)` pairs in order.
  List<(String, String)> streamStatus = const [];

  /// When set, `/ask/stream` ends with this `error` event right after the status events (no
  /// metadata, no tokens).
  String? streamErrorCode;

  /// When set, `/ask/stream` delivers its first [streamGateAt] lines (default: all status
  /// events) and holds the rest until this completes, so a test can look at the pending reply.
  Completer<void>? streamGate;
  int? streamGateAt;

  /// When set, `/ask/stream` replays this payload instead of [answer] (e.g. a provider failure).
  Map<String, Object>? streamAnswer;

  /// Payloads `/ask/stream` replays one per question, in order, before falling back to
  /// [streamAnswer] / [answer] (e.g. "profile required" first, then the real answer).
  final List<Map<String, Object>> streamQueue = [];

  /// Rows of `/curricula/` `majors`; null serves the single CS 202201 row.
  List<Map<String, Object>>? majors;

  /// The full answer payload of `/ask/`; `/ask/stream` replays the same payload as NDJSON.
  static final Map<String, Object> answer = {
    'response': '**Mezuniyet durumu:** 69/125 SU tamamlandı.',
    'intent': 'graduation_status',
    'sources': ['degree_requirements/CS/202201.jsonl', 'course_catalog/current.jsonl'],
    'confidence': {'status': 'verified'},
    'structured_content': {
      'kind': 'course_schedule',
      'crns': ['10323', '11030'],
      'tables': [
        {
          'id': 'weekly',
          'title': 'Haftalık Program',
          'columns': [
            {'key': 'course', 'label': 'Ders'},
            {'key': 'crn', 'label': 'CRN'},
          ],
          'rows': [
            {'course': 'CS 300', 'crn': '10323'},
          ],
        },
      ],
    },
  };

  http.Response _ndjson(Map<String, Object> payload) {
    final text = payload['response'] as String;
    final metadata = {...payload}..remove('response');
    final lines = [
      for (final (stage, state) in streamStatus)
        jsonEncode({'type': 'status', 'stage': stage, 'state': state}),
      if (streamErrorCode != null) jsonEncode({'type': 'error', 'code': streamErrorCode}),
      if (streamErrorCode == null) jsonEncode({'type': 'metadata', 'data': metadata}),
      // Replay in a few chunks, the way the server paces characters.
      for (var i = 0; streamErrorCode == null && i < text.length; i += 12)
        jsonEncode({
          'type': 'token',
          'text': text.substring(
            i,
            i + 12 > text.length ? text.length : i + 12,
          ),
        }),
      if (streamErrorCode == null) jsonEncode({'type': 'done'}),
    ];
    return http.Response.bytes(
      utf8.encode('${lines.join('\n')}\n'),
      200,
      headers: {'content-type': 'application/x-ndjson'},
    );
  }

  int get _future => DateTime.now().millisecondsSinceEpoch ~/ 1000 + 3600;

  http.Response _json(Object body, [int status = 200]) => http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    status,
    headers: {'content-type': 'application/json; charset=utf-8'},
  );

  /// The fake as an HTTP client; honours [streamGate] on `/ask/stream`.
  http.Client get client => _GatedClient(this, _mock);

  MockClient get _mock => MockClient((request) async {
    requests.add(request);
    final path = request.url.path;
    if (path == '/auth/login') {
      if (rejectLogin) return _json({'detail': 'Invalid credentials'}, 401);
      return _json({
        'username': 'student',
        'role': 'student',
        'access_token': 'token-1',
        'token_type': 'bearer',
        'expires_at': _future,
      });
    }
    if (path == '/auth/continue') {
      if (rejectLogin) {
        return _json({
          'detail': {
            'code': 'auth.invalid_credentials',
            'message': 'E-posta ve şifre eşleşmiyor. Kontrol edip tekrar dene.',
          },
        }, 401);
      }
      return _json({
        'username': 'student',
        'role': 'student',
        'access_token': 'token-1',
        'token_type': 'bearer',
        'expires_at': _future,
        'created': createAccount,
      });
    }
    if (request.headers['Authorization'] != 'Bearer token-1') {
      return _json({'detail': 'Unauthorized'}, 401);
    }
    if (path == '/ask/' || path == '/ask/stream') {
      if (askStatus != 200) return _json({'detail': 'limit'}, askStatus);
      if (path == '/ask/') return _json(answer);
      return _ndjson(streamQueue.isNotEmpty ? streamQueue.removeAt(0) : streamAnswer ?? answer);
    }
    if (path.endsWith('/usage')) {
      return _json({
        'limit': 200,
        'remaining': usageRemaining,
        'exempt': false,
      });
    }
    if (path.endsWith('/conversations')) return _json({'conversations': []});
    if (path == '/curricula/') {
      if (failCurricula) return _json({'detail': 'unavailable'}, 503);
      return _json({
        'majors': majors ??
            [
              {
                'program': 'CS',
                'degree_code': 'BSCS',
                'program_name': 'Computer Science and Engineering Undergraduate Program',
                'curriculum_term': '202201',
                'admit_term_label': 'Fall 2022-2023',
                'total_min_su_credits': 125,
              },
            ],
      });
    }
    if (path.endsWith('/transcript') && request.method == 'POST') {
      if (transcriptStatus != 200) {
        return _json({
          'detail': 'Could not read this PDF as a Sabanci transcript',
        }, transcriptStatus);
      }
      return _json({
        'summary': {'id': 't1', 'filename': 'transcript.pdf', 'course_count': 3},
        'matched_course_codes': ['CS 201', 'MATH 101', 'HIST 191'],
        'unmatched_course_codes': [],
        'courses': [],
        'profile_major_update': null,
      });
    }
    if (path.endsWith('/profile') && request.method == 'PUT') {
      if (failProfileSave) return _json({'detail': 'unavailable'}, 503);
      profileComplete = true;
      return _json({'profile': jsonDecode(request.body)});
    }
    if (path.endsWith('/profile') && !profileComplete) {
      return _json({
        'profile': {'major': null, 'curriculum_term': null},
      });
    }
    if (path.endsWith('/profile')) {
      return _json({
        'profile': {
          'major': 'CS',
          'curriculum_term': '202201',
          'academic_year': 3,
        },
      });
    }
    if (path.endsWith('/degree-audit')) {
      return _json({
        'status': 'incomplete',
        'reliability': 'authoritative',
        'total_min_su_credits': 125,
        'completed_su_credits': 69,
        'categories': [
          {
            'category': 'required_courses',
            'required_su_credits': 29,
            'completed_su_credits': 25,
            'remaining_su_credits': 4,
          },
        ],
        'missing_required_courses': ['CS 395'],
      });
    }
    if (path.endsWith('/gpa')) return _json({'gpa': 3.59});
    if (path.endsWith('/courses')) {
      return _json({
        'courses': [
          {
            'id': 'a1',
            'code': 'CS 201',
            'title': 'Programming Fundamentals',
            'su_credits': 3,
            'grade': 'A',
          },
        ],
      });
    }
    if (path == '/courses/') {
      return _json({
        'courses': [
          {
            'id': 'b2',
            'code': 'CS 300',
            'title': 'Data Structures',
            'su_credits': 3,
          },
        ],
      });
    }
    return _json({'detail': 'not found'}, 404);
  });
}

/// Passes requests to the mock backend; while [FakeBackend.streamGate] is pending, an NDJSON
/// response stops after its `status` lines until the gate completes.
class _GatedClient extends http.BaseClient {
  _GatedClient(this._backend, this._inner);
  final FakeBackend _backend;
  final http.Client _inner;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final response = await _inner.send(request);
    final gate = _backend.streamGate;
    if (gate == null || request.url.path != '/ask/stream') return response;
    final lines = utf8.decode(await response.stream.toBytes()).split('\n');
    final holdAt = _backend.streamGateAt ??
        lines.indexWhere((line) => !line.contains('"type":"status"'));
    final body = StreamController<List<int>>();
    () async {
      for (var i = 0; i < lines.length; i++) {
        if (i == holdAt) await gate.future;
        body.add(utf8.encode('${lines[i]}\n'));
      }
      await body.close();
    }();
    return http.StreamedResponse(
      body.stream,
      response.statusCode,
      headers: response.headers,
    );
  }
}

Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
}

Future<void> signInWith(
  WidgetTester tester,
  String username,
  String password,
) async {
  await tester.enterText(find.byKey(const Key('username')), username);
  await tester.enterText(find.byKey(const Key('password')), password);
  await tapVisible(tester, find.byKey(const Key('sign-in')));
  await tester.pumpAndSettle();
}

Map<String, Object> signedIn({int? expiresAt}) => {
  'session': jsonEncode({
    'username': 'student',
    'role': 'student',
    'access_token': 'token-1',
    'expires_at':
        expiresAt ?? DateTime.now().millisecondsSinceEpoch ~/ 1000 + 3600,
  }),
};

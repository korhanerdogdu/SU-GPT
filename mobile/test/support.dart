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

  /// The full answer payload of `/ask/`; `/ask/stream` replays the same payload as NDJSON.
  static final Map<String, Object> answer = {
    'response': '**Mezuniyet durumu:** 69/125 SU tamamlandı.',
    'intent': 'graduation_status',
    'sources': ['Degree requirements · CS · 202201', 'Course catalog'],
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
      jsonEncode({'type': 'metadata', 'data': metadata}),
      // Replay in a few chunks, the way the server paces characters.
      for (var i = 0; i < text.length; i += 12)
        jsonEncode({
          'type': 'token',
          'text': text.substring(
            i,
            i + 12 > text.length ? text.length : i + 12,
          ),
        }),
      jsonEncode({'type': 'done'}),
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

  MockClient get client => MockClient((request) async {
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
      return path == '/ask/' ? _json(answer) : _ndjson(answer);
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
      return _json({
        'majors': [
          {
            'program': 'CS',
            'degree_code': 'BSCS',
            'curriculum_term': '202201',
            'admit_term_label': 'Fall 2022-2023',
            'total_min_su_credits': 125,
          },
        ],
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

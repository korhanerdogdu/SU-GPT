import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// A fake adviSU backend. Records every request so tests can assert on what was sent.
class FakeBackend {
  final List<http.Request> requests = [];
  bool rejectLogin = false;
  int askStatus = 200;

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
    if (request.headers['Authorization'] != 'Bearer token-1') {
      return _json({'detail': 'Unauthorized'}, 401);
    }
    if (path == '/ask/') {
      if (askStatus != 200) return _json({'detail': 'limit'}, askStatus);
      return _json({
        'response': '**Mezuniyet durumu:** 69/125 SU tamamlandı.',
        'intent': 'graduation_status',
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
      });
    }
    if (path.endsWith('/usage')) {
      return _json({'limit': 200, 'remaining': 199, 'exempt': false});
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

import 'dart:async';

import 'package:advisu_mobile/api.dart';
import 'package:advisu_mobile/l10n.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support.dart';

void main() {
  late FakeBackend backend;
  late ApiClient api;

  setUp(() {
    backend = FakeBackend();
    api = ApiClient(baseUrl: 'http://test.local', client: backend.client);
  });

  test(
    'login stores the bearer token and sends it on later requests',
    () async {
      final session = await api.login('student', 'student');
      expect(session.username, 'student');
      expect(session.isAdmin, isFalse);
      expect(session.isExpired, isFalse);

      final usage = await api.usage('student');
      expect(usage.remaining, 199);
      expect(usage.usedFraction, closeTo(0.005, 1e-9));
      expect(backend.requests.last.headers['Authorization'], 'Bearer token-1');
    },
  );

  test('rejected login surfaces the status and never sets a token', () async {
    backend.rejectLogin = true;
    await expectLater(
      api.login('student', 'wrong'),
      throwsA(isA<ApiException>().having((e) => e.status, 'status', 401)),
    );
    expect(api.token, isNull);
  });

  test(
    'continueWithEmail signs in or creates in one call and reports which',
    () async {
      backend.createAccount = true;
      final result = await api.continueWithEmail(
        'ada@sabanciuniv.edu',
        'maple-river-lantern',
        language: 'en',
      );
      expect(result.created, isTrue);
      expect(result.session.username, 'student');
      expect(api.token, 'token-1');
      final request = backend.requests.single;
      expect(request.url.path, '/auth/continue');
      expect(request.body, contains('"language":"en"'));
    },
  );

  test(
    'continueWithEmail surfaces the localised server message and its code',
    () async {
      backend.rejectLogin = true;
      await expectLater(
        api.continueWithEmail(
          'ada@sabanciuniv.edu',
          'wrong-password',
          language: 'tr',
        ),
        throwsA(
          isA<ApiException>()
              .having((e) => e.status, 'status', 401)
              .having((e) => e.code, 'code', 'auth.invalid_credentials')
              .having((e) => e.message, 'message', contains('eşleşmiyor')),
        ),
      );
      expect(api.token, isNull);
    },
  );

  test(
    'ask posts the stable multipart contract and parses the structured answer',
    () async {
      await api.login('student', 'student');
      final answer = await api.ask(
        username: 'student',
        question: 'Mezuniyet durumumu hesapla',
        sessionId: 'm-1',
      );

      final request = backend.requests.last;
      expect(request.url.path, '/ask/');
      expect(
        request.headers['content-type'],
        startsWith('multipart/form-data'),
      );
      expect(request.body, contains('Mezuniyet durumumu hesapla'));
      expect(request.body, contains('m-1'));

      expect(answer.verified, isTrue);
      expect(answer.intent, 'graduation_status');
      expect(answer.crns, ['10323', '11030']);
      expect(answer.tables.single.columns.map((c) => c.label), ['Ders', 'CRN']);
      expect(answer.tables.single.rows.single['course'], 'CS 300');
    },
  );

  test('askStream reports known pipeline steps in order and ignores unknown ones', () async {
    await api.login('student', 'student');
    backend.streamStatus = const [
      ('understand', 'active'),
      ('understand', 'done'),
      ('telepathy', 'active'), // a newer server's stage: ignored
      ('search', 'thinking'), // an unknown state: ignored
      ('search', 'active'),
      ('search', 'done'),
      ('write', 'active'),
      ('write', 'done'),
    ];
    final statuses = <String>[];
    final tokens = StringBuffer();
    final answer = await api.askStream(
      username: 'student',
      question: 'CS 300 önkoşulu ne?',
      sessionId: 'm-1',
      onToken: tokens.write,
      onStatus: (stage, state) => statuses.add('$stage:$state'),
    );
    expect(statuses, [
      'understand:active',
      'understand:done',
      'search:active',
      'search:done',
      'write:active',
      'write:done',
    ]);
    expect(answer.text, FakeBackend.answer['response']);
    expect(tokens.toString(), answer.text);
    expect(answer.verified, isTrue);
  });

  test('askStream treats pipeline and HTTP error events as failures', () async {
    await api.login('student', 'student');
    backend
      ..streamStatus = const [('understand', 'active')]
      ..streamErrorCode = 'pipeline_error';
    final statuses = <String>[];
    await expectLater(
      api.askStream(
        username: 'student',
        question: 'x',
        sessionId: 'm-1',
        onToken: (_) {},
        onStatus: (stage, state) => statuses.add('$stage:$state'),
      ),
      throwsA(
        isA<ApiException>()
            .having((e) => e.status, 'status', 500)
            .having((e) => e.code, 'code', 'pipeline_error'),
      ),
    );
    expect(statuses, ['understand:active']);

    backend.streamErrorCode = 'http_503';
    await expectLater(
      api.askStream(username: 'student', question: 'x', sessionId: 'm-1', onToken: (_) {}),
      throwsA(isA<ApiException>().having((e) => e.status, 'status', 503)),
    );

    // The deadline keeps what arrived (here: nothing) instead of failing.
    backend.streamErrorCode = 'stream_deadline';
    final partial = await api.askStream(
      username: 'student',
      question: 'x',
      sessionId: 'm-1',
      onToken: (_) {},
    );
    expect(partial.text, isEmpty);
  });

  test('askStream passes the additive "incomplete" state of an unanswered question', () async {
    await api.login('student', 'student');
    backend.streamStatus = const [
      ('understand', 'active'),
      ('understand', 'done'),
      ('write', 'active'),
      ('write', 'incomplete'),
    ];
    final statuses = <String>[];
    await api.askStream(
      username: 'student',
      question: 'x',
      sessionId: 'm-1',
      onToken: (_) {},
      onStatus: (stage, state) => statuses.add('$stage:$state'),
    );
    expect(statuses.last, 'write:incomplete');
  });

  test('askStream stops when cancelled: the subscription ends and AskCancelled is thrown', () async {
    await api.login('student', 'student');
    final gate = Completer<void>();
    backend
      ..streamStatus = const [('understand', 'active')]
      ..streamGate = gate;
    final stop = Completer<void>();
    final statuses = <String>[];
    final pending = api.askStream(
      username: 'student',
      question: 'x',
      sessionId: 'm-1',
      onToken: (_) => fail('no token after Stop'),
      onStatus: (stage, state) {
        statuses.add('$stage:$state');
        if (!stop.isCompleted) stop.complete();
      },
      cancel: stop.future,
    );
    await expectLater(pending, throwsA(isA<AskCancelled>()));
    gate.complete(); // the rest of the answer arrives too late: nothing is delivered
    await Future<void>.delayed(Duration.zero);
    expect(statuses, ['understand:active']);
  });

  test('every pipeline stage has a label in both catalogues', () {
    for (final stage in progressStages) {
      for (final locale in supportedLocales) {
        expect(catalogueKeys(locale), contains('step.$stage'));
      }
    }
    expect(translate('tr', 'stepsSummary', {'count': 3}), '3 adımda hazırlandı');
    expect(translate('en', 'stepsSummary', {'count': 3}), 'Prepared in 3 steps');
    expect(translate('en', 'stepsSummaryOne'), 'Prepared in 1 step');
  });

  test('an exhausted allowance is reported as HTTP 429', () async {
    await api.login('student', 'student');
    backend.askStatus = 429;
    await expectLater(
      api.ask(username: 'student', question: 'x', sessionId: 'm-1'),
      throwsA(isA<ApiException>().having((e) => e.status, 'status', 429)),
    );
  });

  test('degree audit keeps the server arithmetic and only derives a display fraction', () async {
    await api.login('student', 'student');
    final audit = await api.degreeAudit('student');
    expect(audit.available, isTrue);
    expect(audit.completedSu, 69);
    expect(audit.totalSu, 125);
    expect(audit.fraction, closeTo(69 / 125, 1e-9));
    expect(audit.categories.single.name, 'required courses');
    expect(audit.missingRequired, ['CS 395']);
  });

  test('an unavailable audit is not rendered as a number', () {
    final audit = DegreeAudit.fromJson({
      'status': 'unknown',
      'reliability': 'unavailable',
      'message': 'Profil eksik',
    });
    expect(audit.available, isFalse);
    expect(audit.fraction, 0);
  });

  test('saving courses sends ids, statuses and only known grades', () async {
    await api.login('student', 'student');
    await api.saveUserCourses('student', [
      Course(id: 'a1', code: 'CS 201', title: 't', suCredits: 3, grade: 'A'),
      Course(id: 'b2', code: 'CS 300', title: 't', suCredits: 3),
    ]);
    final body = backend.requests.last.body;
    expect(body, contains('"course_ids":["a1","b2"]'));
    expect(body, contains('"grades":{"a1":"A"}'));
  });

  test('curricula keep the registry program name; a partial profile is incomplete', () async {
    await api.login('student', 'student');
    final row = (await api.curricula()).single;
    expect(row.programName, 'Computer Science and Engineering Undergraduate Program');
    expect(Profile(major: 'CS').isComplete, isFalse);
    expect(Profile(major: '', curriculumTerm: '202201').isComplete, isFalse);
    expect(Profile(major: 'CS', curriculumTerm: '202201').isComplete, isTrue);
  });

  test('saveProfile can leave the academic year untouched', () async {
    await api.login('student', 'student');
    final row = (await api.curricula()).single;
    await api.saveProfile('student', curriculum: row, setAcademicYear: false);
    expect(backend.requests.last.body, isNot(contains('academic_year')));
    await api.saveProfile('student', curriculum: row);
    expect(backend.requests.last.body, contains('"academic_year":null'));
  });

  test('uploadTranscript posts the PDF as multipart "file" and reports matched codes', () async {
    await api.login('student', 'student');
    final result = await api.uploadTranscript(
      'ada@sabanciuniv.edu',
      filename: 'transcript.pdf',
      bytes: '%PDF-1.4'.codeUnits,
    );
    expect(result.matched, ['CS 201', 'MATH 101', 'HIST 191']);
    final request = backend.requests.last;
    expect(request.url.path, '/users/ada%40sabanciuniv.edu/transcript');
    expect(request.headers['Authorization'], 'Bearer token-1');
    expect(request.body, contains('filename="transcript.pdf"'));
    expect(request.body.toLowerCase(), contains('content-type: application/pdf'));

    backend.transcriptStatus = 422;
    await expectLater(
      api.uploadTranscript('student', filename: 'x.pdf', bytes: const [37]),
      throwsA(isA<ApiException>().having((e) => e.message, 'message', contains('Could not read'))),
    );
  });

  test('onboarding display helpers follow the web rules', () {
    expect(programDisplayName('tr', 'CS'), 'Bilgisayar Bilimi ve Mühendisliği');
    expect(programDisplayName('en', 'CS'), 'Computer Science and Engineering');
    expect(programDisplayName('en', 'XYZ', 'Xyz Studies Undergraduate Program'), 'Xyz Studies');
    expect(programDisplayName('tr', 'XYZ'), 'XYZ');
    expect(termDisplayLabel('tr', 'Spring 2023-2024'), 'Bahar 2023-2024');
    expect(termDisplayLabel('en', 'Fall 2024-2025'), 'Fall 2024-2025');
    expect(greetingName('tr', 'ilkay.su@sabanciuniv.edu'), 'İlkay');
    expect(greetingName('en', 'student'), 'Student');
    expect(greetingName('en', ''), '');
  });

  test('session ids are unique and prefixed', () {
    final ids = {for (var i = 0; i < 50; i++) newSessionId()};
    expect(ids.length, 50);
    expect(ids.every((id) => id.startsWith('m-') && id.length == 18), isTrue);
  });

  test('Turkish and English catalogues stay symmetric', () {
    expect(catalogueKeys('tr'), catalogueKeys('en'));
    expect(
      translate('tr', 'coursesCount', {'count': 2, 'su': 6}),
      '2 ders · 6 SU',
    );
    expect(translate('en', 'missing-key'), 'missing-key');
    // Locale-aware upper case: Turkish keeps the dotted İ.
    expect(upperFor('tr', 'Akademik danışman'), 'AKADEMİK DANIŞMAN');
    expect(upperFor('en', 'Academic advisor'), 'ACADEMIC ADVISOR');
  });

  test('an academic what-if answer keeps its table and ignores the web-only view', () {
    final answer = Answer.fromJson({
      'response': 'CS 300 dersini aldığını varsayarsak: toplam SU kredin 28 → 31 olur.',
      'intent': 'course_requirement_lookup',
      'model_used': false,
      'confidence': {'status': 'verified'},
      'structured_content': {
        'kind': 'academic_tool',
        'tool': 'whatif_add_courses',
        'view': {
          'type': 'whatif',
          'headline': 'CS 300 dersini geçersen toplam SU kredin 28 → 31 olur (+3 SU); mezuniyete 94 SU kalır.',
          'rows': [
            {'key': 'total', 'label': 'Toplam SU kredisi', 'before': 28, 'after': 31, 'required': 125, 'delta': 3},
          ],
          'context': {'label': 'CS · 2023-2024 Güz müfredatı', 'url': null},
        },
        'tables': [
          {
            'id': 'academic-tool-whatif_add_courses',
            'title': 'Önce / sonra',
            'columns': [
              {'key': 'c0', 'label': 'Koşul'},
              {'key': 'c1', 'label': 'Şimdi'},
              {'key': 'c2', 'label': 'Dersi geçersem'},
              {'key': 'c3', 'label': 'Kalan'},
            ],
            'rows': [
              {'c0': 'Bölüm zorunlu dersleri', 'c1': '6/29 SU', 'c2': '9/29 SU', 'c3': '20 SU'},
            ],
          },
          {'id': 'broken', 'columns': 'not-a-list', 'rows': [1, 2]},
          {'id': 'no-keys', 'columns': [{'label': 'x'}, 7], 'rows': []},
          'not-a-table',
        ],
      },
    });

    expect(answer.verified, isTrue);
    expect(answer.kind, 'academic_tool');
    expect(answer.tables, hasLength(1));
    final table = answer.tables.single;
    expect(table.columns.map((c) => c.label), ['Koşul', 'Şimdi', 'Dersi geçersem', 'Kalan']);
    expect(table.rows.single['c2'], '9/29 SU');
  });

  test('a table with a malformed row keeps its valid rows', () {
    final answer = Answer.fromJson({
      'response': 'x',
      'structured_content': {
        'tables': [
          {
            'title': 7,
            'columns': [
              {'key': 'a', 'label': 'A'},
            ],
            'rows': [
              {'a': '1'},
              'oops',
              null,
            ],
          },
        ],
      },
    });
    expect(answer.tables.single.title, '');
    expect(answer.tables.single.rows, [
      {'a': '1'},
    ]);
  });
}

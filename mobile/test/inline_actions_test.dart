import 'dart:convert';

import 'package:advisu_mobile/api.dart';
import 'package:advisu_mobile/sources.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'onboarding_test.dart' show pumpChat, tapAndSettle, twoPrograms;
import 'support.dart';

/// What the server says when it needs the program and entry term first.
final Map<String, Object> profileRequired = {
  'response': 'Bunu yanıtlayabilmem için önce programını ve giriş dönemini bilmem gerekiyor.',
  'intent': 'graduation_status',
  'profile_required': true,
  'sources': <String>[],
  'confidence': {'status': 'abstained'},
};

/// What the server says when it needs the course history first.
final Map<String, Object> historyRequired = {
  'response': 'Bunu hesaplamam için aldığın dersleri bilmem gerekiyor.',
  'intent': 'graduation_status',
  'course_history_required': true,
  'sources': <String>[],
  'confidence': {'status': 'abstained'},
};

/// Questions sent to `/ask/stream`, in order.
List<String> asked(FakeBackend backend) => [
  for (final request in backend.requests.where((r) => r.url.path == '/ask/stream'))
    RegExp(r'name="question"\r\n(?:[^\r]+\r\n)*\r\n([^\r]*)').firstMatch(request.body)?.group(1) ?? '',
];

Future<void> ask(WidgetTester tester, String question) async {
  await tester.enterText(find.byKey(const Key('composer')), question);
  await tester.pump();
  await tester.tap(find.byKey(const Key('send')));
  await tester.pumpAndSettle();
}

/// Lets the "ask again after a short beat" timer fire and the new answer arrive.
Future<void> afterBeat(WidgetTester tester) async {
  await tester.pump(const Duration(seconds: 1));
  await tester.pumpAndSettle();
}

void main() {
  group('plain-language source names', () {
    test('names engine and file identifiers the way a student would (same cases as the web)', () {
      expect(describeSource("Deterministic GPA projection (student's own course-history grades)", 'tr'), 'Ders geçmişindeki notların');
      expect(describeSource('degree_requirements/CS/202301.jsonl', 'tr'), 'CS mezuniyet koşulları (2023-2024 girişliler)');
      expect(describeSource('schedule/202502.jsonl', 'tr'), '2025-2026 Bahar resmî ders programı');
      expect(describeSource('raw/202502/20022/new_app.html', 'en'), 'Spring 2025-2026 course syllabi');
      expect(
        describeSource('suggested_programs/sources/cs_sampleprograms_v2.xlsx_-_fast_track_2_1.pdf, page 2', 'tr'),
        'CS için önerilen ders planı',
      );
      expect(describeSource('minors/ANALY-MINOR/202401.jsonl', 'en'), 'ANALY minor requirements (2024-2025)');
      expect(describeSource('Deterministic degree audit', 'en'), "Your course history and your program's graduation requirements");
    });

    test('never shows a file extension and removes duplicates', () {
      expect(
        describeSources(['course_catalog/current.jsonl', 'course_catalog/current.jsonl', 'notes_2024.xlsx'], 'tr'),
        ['Sabancı ders kataloğu', 'Belge: notes 2024'],
      );
      expect(termLabel('202501', 'tr'), '2025-2026 Güz');
      expect(termLabel('202502', 'en'), 'Spring 2025-2026');
      expect(termLabel('2025', 'en'), '2025');
    });

    test('the answer contract carries the "needs input" flags', () {
      final answer = Answer.fromJson({...profileRequired, 'course_history_required': true});
      expect(answer.profileRequired, isTrue);
      expect(answer.courseHistoryRequired, isTrue);
      expect(Answer.fromJson(FakeBackend.answer).profileRequired, isFalse);
    });
  });

  group('in-chat actions', () {
    testWidgets('a missing profile shows the program/term picker in the answer, saves it and asks again', (tester) async {
      final backend = FakeBackend()
        ..majors = twoPrograms()
        ..streamStatus = const [('understand', 'active'), ('understand', 'done'), ('profile', 'active'), ('profile', 'done')]
        ..streamQueue.add(profileRequired);
      await pumpChat(tester, backend);

      await ask(tester, 'Mezuniyete ne kaldı?');
      expect(find.text('Önce birkaç bilgiye ihtiyacım var'), findsOneWidget);
      expect(find.textContaining('adımda hazırlandı'), findsNothing);
      expect(find.byKey(const Key('inline-profile')), findsOneWidget);
      expect(find.text('Hangi programdasın?'), findsOneWidget);
      expect(find.text('Bilgisayar Bilimi ve Mühendisliği'), findsOneWidget);

      await tapAndSettle(tester, find.byKey(const Key('inline-program-CS')));
      expect(find.text('Güzel. Hangi dönem başladın?'), findsOneWidget);
      // "Change program" goes back one step without saving anything.
      await tapAndSettle(tester, find.byKey(const Key('inline-change-program')));
      expect(find.byKey(const Key('inline-program-ECON')), findsOneWidget);
      await tapAndSettle(tester, find.byKey(const Key('inline-program-CS')));
      await tapAndSettle(tester, find.byKey(const Key('inline-term-202401')));

      final put = backend.requests.singleWhere((r) => r.method == 'PUT' && r.url.path.endsWith('/profile'));
      expect(put.url.path, '/users/student/profile');
      expect(jsonDecode(put.body), {
        'major': 'CS',
        'degree_code': 'BSCS',
        'admission_term': '202401',
        'curriculum_term': '202401',
      });
      expect(find.text('Kaydettim, sorunu şimdi yanıtlıyorum.'), findsOneWidget);
      expect(find.byKey(const Key('inline-program-options')), findsNothing);
      expect(asked(backend), ['Mezuniyete ne kaldı?']);

      await afterBeat(tester);
      expect(asked(backend), ['Mezuniyete ne kaldı?', 'Mezuniyete ne kaldı?']);
      expect(find.text('Doğrulandı'), findsOneWidget);
      // The first reply keeps its confirmation, not a fresh picker.
      expect(find.byKey(const Key('inline-profile')), findsNothing);
    });

    testWidgets('a missing course history offers the transcript upload, then asks again', (tester) async {
      final backend = FakeBackend()..streamQueue.add(historyRequired);
      var picks = 0;
      await pumpChat(
        tester,
        backend,
        picker: () async {
          picks++;
          return (name: 'transkript.pdf', bytes: utf8.encode('%PDF-1.4 fake'));
        },
      );

      await ask(tester, 'Mezuniyete ne kaldı?');
      expect(find.text('Transkriptini yükle (PDF)'), findsOneWidget);
      expect(find.text('Ya da aldığın dersleri notlarıyla birlikte sohbete yapıştırabilirsin.'), findsOneWidget);
      expect(tester.getSize(find.byKey(const Key('inline-upload-transcript'))).height, greaterThanOrEqualTo(48));

      await tapAndSettle(tester, find.byKey(const Key('inline-upload-transcript')));
      expect(picks, 1);
      final upload = backend.requests.singleWhere((r) => r.url.path.endsWith('/transcript'));
      expect(upload.url.path, '/users/student/transcript');
      expect(upload.body, contains('name="file"; filename="transkript.pdf"'));
      expect(find.text('3 dersini ekledim.'), findsOneWidget);

      await afterBeat(tester);
      expect(asked(backend), ['Mezuniyete ne kaldı?', 'Mezuniyete ne kaldı?']);
      expect(find.text('Doğrulandı'), findsOneWidget);
    });

    testWidgets('pasting the courses into the chat answers the waiting question too', (tester) async {
      final backend = FakeBackend()
        ..streamQueue.addAll([
          historyRequired,
          {
            'response': 'Ders geçmişine 5 ders ekledim.',
            'intent': 'course_history_update',
            'sources': <String>[],
            'confidence': {'status': 'verified'},
          },
        ]);
      await pumpChat(tester, backend);

      await ask(tester, 'Mezuniyete ne kaldı?');
      await ask(tester, 'CS 201 A, MATH 101 B+, HIST 191 A-');
      await afterBeat(tester);
      expect(asked(backend), ['Mezuniyete ne kaldı?', 'CS 201 A, MATH 101 B+, HIST 191 A-', 'Mezuniyete ne kaldı?']);
    });

    testWidgets('an unreadable transcript is explained and the button stays', (tester) async {
      final backend = FakeBackend()
        ..transcriptStatus = 422
        ..streamQueue.add(historyRequired);
      await pumpChat(tester, backend, picker: () async => (name: 'scan.pdf', bytes: utf8.encode('%PDF')));
      await ask(tester, 'Mezuniyete ne kaldı?');
      await tapAndSettle(tester, find.byKey(const Key('inline-upload-transcript')));
      expect(find.textContaining('Transkripti okuyamadım: Could not read this PDF as a Sabanci transcript.'), findsOneWidget);
      expect(find.byKey(const Key('inline-upload-transcript')), findsOneWidget);
      await afterBeat(tester);
      expect(asked(backend), ['Mezuniyete ne kaldı?']);
    });

    testWidgets('English mirrors the Turkish cards', (tester) async {
      final backend = FakeBackend()..streamQueue.add(historyRequired);
      await pumpChat(tester, backend, locale: 'en');
      await ask(tester, 'What is left until graduation?');
      expect(find.text('Upload your transcript (PDF)'), findsOneWidget);
      expect(find.text("Or paste the courses you've taken, with grades, into the chat."), findsOneWidget);
    });
  });
}

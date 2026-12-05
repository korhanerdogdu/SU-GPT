import 'dart:convert';

import 'package:advisu_mobile/design/tokens.dart';
import 'package:advisu_mobile/main.dart';
import 'package:advisu_mobile/pdf_picker.dart';
import 'package:advisu_mobile/state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'support.dart';

/// Two programs (CS, ECON), four entry terms each — the same fixture as the web test.
List<Map<String, Object>> twoPrograms() => [
  for (final term in ['202401', '202501', '202301', '202201'])
    for (final program in ['CS', 'ECON'])
      {
        'program': program,
        'degree_code': 'BS$program',
        'program_name': '$program Undergraduate Program',
        'curriculum_term': term,
        'admit_term_label': 'Fall ${term.substring(0, 4)}-${int.parse(term.substring(0, 4)) + 1}',
        'total_min_su_credits': 125,
      },
];

FakeBackend newStudent() => FakeBackend()
  ..profileComplete = false
  ..majors = twoPrograms();

Future<AppState> pumpChat(
  WidgetTester tester,
  FakeBackend backend, {
  String locale = 'tr',
  bool dark = false,
  Size size = const Size(390, 844),
  double textScale = 1,
  bool reducedMotion = false,
  PdfPicker? picker,
}) async {
  tester.view.physicalSize = size * 3;
  tester.view.devicePixelRatio = 3;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  if (reducedMotion) {
    tester.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
  }
  addTearDown(() {
    tester.view.reset();
    tester.platformDispatcher.clearAllTestValues();
  });
  SharedPreferences.setMockInitialValues({...signedIn(), 'locale': locale, 'theme': dark ? 'dark' : 'light'});
  final state = AppState(
    await SharedPreferences.getInstance(),
    httpClient: backend.client,
    pickPdf: picker ?? () async => null,
  );
  await tester.pumpWidget(AdvisuApp(state: state));
  await tester.pumpAndSettle();
  return state;
}

Future<void> tapAndSettle(WidgetTester tester, Finder finder) async {
  await tapVisible(tester, finder);
  await tester.pumpAndSettle();
}

/// Program CS, entry term Fall 2024-2025: leaves the flow on the transcript step.
Future<void> answerProgramAndTerm(WidgetTester tester) async {
  await tapAndSettle(tester, find.byKey(const Key('program-CS')));
  await tapAndSettle(tester, find.byKey(const Key('term-202401')));
}

Iterable<String> askedQuestions(FakeBackend backend) =>
    backend.requests.where((r) => r.url.path.startsWith('/ask')).map((r) => r.body);

void main() {
  group('chat onboarding', () {
    testWidgets('asks program, entry term and transcript as chat turns, then offers three starters', (tester) async {
      final backend = newStudent();
      await pumpChat(tester, backend);

      expect(find.byKey(const Key('chat-onboarding')), findsOneWidget);
      expect(find.byKey(const Key('chat-empty')), findsNothing);
      expect(find.text('Merhaba, Student! Sana uygun yanıtlar verebilmem için birkaç kısa sorum var.'), findsOneWidget);
      expect(find.text('Hangi programdasın?'), findsOneWidget);
      expect(find.text('Adım 1/3'), findsOneWidget);
      // Programs by their student-facing names; "not listed" is always offered.
      expect(find.text('Bilgisayar Bilimi ve Mühendisliği'), findsOneWidget);
      expect(find.text('Ekonomi'), findsOneWidget);
      expect(find.text('Programım listede yok'), findsOneWidget);

      // 2 · entry term, newest first, in Turkish season names.
      await tapAndSettle(tester, find.byKey(const Key('program-CS')));
      expect(find.text('Bilgisayar Bilimi ve Mühendisliği'), findsOneWidget); // now the student's reply
      expect(find.byKey(const Key('program-ECON')), findsNothing);
      expect(find.text('Güzel. Hangi dönem başladın?'), findsOneWidget);
      expect(find.text('Adım 2/3'), findsOneWidget);
      final termKeys = find
          .byWidgetPredicate((w) => w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.startsWith('term-2'))
          .evaluate()
          .map((e) => (e.widget.key! as ValueKey<String>).value)
          .toList();
      expect(termKeys, ['term-202501', 'term-202401', 'term-202301', 'term-202201']);
      expect(
        [for (final key in termKeys) tester.widget<Text>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(Text))).data],
        ['Güz 2025-2026', 'Güz 2024-2025', 'Güz 2023-2024', 'Güz 2022-2023'],
      );

      // Saved through the existing profile endpoint; the academic year is left alone.
      await tapAndSettle(tester, find.byKey(const Key('term-202401')));
      final put = backend.requests.singleWhere((r) => r.method == 'PUT' && r.url.path.endsWith('/profile'));
      expect(put.url.path, '/users/student/profile');
      expect(jsonDecode(put.body), {
        'major': 'CS',
        'degree_code': 'BSCS',
        'admission_term': '202401',
        'curriculum_term': '202401',
      });
      expect(find.text('Güz 2024-2025'), findsOneWidget);
      expect(find.text('Kaydettim. İstediğin zaman profilinden değiştirebilirsin.'), findsOneWidget);
      expect(find.text('Adım 3/3'), findsOneWidget);
      expect(find.text('Transkriptini ekle'), findsOneWidget);

      // 3 · skip the transcript; three starters close the flow.
      await tapAndSettle(tester, find.byKey(const Key('onboarding-skip')));
      expect(find.text('Şimdilik geç'), findsOneWidget);
      expect(find.text('Hazırız. Şunlardan biriyle başlayabilirsin:'), findsOneWidget);
      expect(find.byKey(const Key('onboarding-progress')), findsNothing);
      expect(find.byKey(const Key('onboarding-later')), findsNothing);
      for (var i = 0; i < 3; i++) {
        expect(find.byKey(Key('onboarding-starter-$i')), findsOneWidget);
      }
      expect(find.byKey(const Key('onboarding-starter-3')), findsNothing);
      // Deterministic UI only: nothing was sent to the answer endpoints so far.
      expect(askedQuestions(backend), isEmpty);
      expect(backend.requests.where((r) => r.url.path.endsWith('/usage')), hasLength(1));

      await tapAndSettle(tester, find.byKey(const Key('onboarding-starter-0')));
      expect(find.byKey(const Key('chat-onboarding')), findsNothing);
      expect(find.byKey(const Key('chat-thread')), findsOneWidget);
      expect(askedQuestions(backend).single, contains('Mezuniyete ne kaldı?'));
      expect(find.text('Doğrulandı'), findsOneWidget);
    });

    testWidgets('the Profile tab shows the profile saved during onboarding', (tester) async {
      final backend = newStudent();
      await pumpChat(tester, backend);
      await answerProgramAndTerm(tester);
      await tester.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text('Profil')));
      await tester.pumpAndSettle();
      // Profile = program, entry term, year and account; the degree audit lives in the chat.
      final program = tester.widget<DropdownButtonFormField<String>>(find.byKey(const Key('program')));
      expect(program.initialValue, 'CS');
      expect(find.byKey(const Key('audit-completed')), findsNothing);
    });

    testWidgets('an attached transcript goes to the existing upload endpoint as a PDF', (tester) async {
      final backend = newStudent();
      var picks = 0;
      await pumpChat(
        tester,
        backend,
        picker: () async {
          picks++;
          return (name: 'transkript.pdf', bytes: utf8.encode('%PDF-1.4 fake'));
        },
      );
      await answerProgramAndTerm(tester);
      await tapAndSettle(tester, find.byKey(const Key('onboarding-attach')));

      expect(picks, 1);
      final upload = backend.requests.singleWhere((r) => r.url.path.endsWith('/transcript'));
      expect(upload.method, 'POST');
      expect(upload.url.path, '/users/student/transcript');
      expect(upload.headers['content-type'], startsWith('multipart/form-data'));
      expect(upload.body, contains('name="file"; filename="transkript.pdf"'));
      expect(upload.body.toLowerCase(), contains('content-type: application/pdf'));
      expect(find.text('transkript.pdf eklendi'), findsOneWidget);
      expect(find.text('3 dersini ekledim.'), findsOneWidget);
      expect(find.text('Hazırız. Şunlardan biriyle başlayabilirsin:'), findsOneWidget);
      expect(askedQuestions(backend), isEmpty);
    });

    testWidgets('an unreadable transcript is explained warmly and the flow still finishes', (tester) async {
      final backend = newStudent()..transcriptStatus = 422;
      await pumpChat(tester, backend, picker: () async => (name: 'scan.pdf', bytes: utf8.encode('%PDF')));
      await answerProgramAndTerm(tester);
      await tapAndSettle(tester, find.byKey(const Key('onboarding-attach')));
      expect(
        find.text(
          'Transkripti okuyamadım: Could not read this PDF as a Sabanci transcript. '
          'Derslerini Dersler sayfasından da ekleyebilirsin.',
        ),
        findsOneWidget,
      );
      expect(find.byKey(const Key('onboarding-starter-0')), findsOneWidget);
    });

    testWidgets('cancelling the file picker stays on the transcript step', (tester) async {
      final backend = newStudent();
      await pumpChat(tester, backend);
      await answerProgramAndTerm(tester);
      await tapAndSettle(tester, find.byKey(const Key('onboarding-attach')));
      expect(backend.requests.where((r) => r.url.path.endsWith('/transcript')), isEmpty);
      expect(find.byKey(const Key('onboarding-attach')), findsOneWidget);
      expect(find.text('Adım 3/3'), findsOneWidget);
    });

    testWidgets('a student whose program is missing continues without a profile; no orphan option', (tester) async {
      final backend = newStudent();
      await pumpChat(tester, backend);
      // 2 programs + "not listed" = 3 options; the odd last one spans the row.
      final cs = tester.getRect(find.byKey(const Key('program-CS')));
      final econ = tester.getRect(find.byKey(const Key('program-ECON')));
      final unlisted = tester.getRect(find.byKey(const Key('program-unlisted')));
      expect(cs.top, econ.top);
      expect(unlisted.left, cs.left);
      expect(unlisted.right, econ.right);
      expect(cs.height, econ.height);
      // Code badges hug their text instead of filling the option.
      final badge = tester.getSize(find.ancestor(of: find.text('CS'), matching: find.byType(Container)).first);
      expect(badge.width, lessThan(cs.width / 2));
      // The first question stays in view when the list arrives (no jump to the end).
      expect(tester.getRect(find.byKey(const Key('onboarding-progress'))).top, greaterThan(0));
      expect(tester.getRect(find.text('Hangi programdasın?')).bottom, lessThan(844));

      await tapAndSettle(tester, find.byKey(const Key('program-unlisted')));
      expect(find.text('Programım listede yok'), findsOneWidget);
      expect(find.textContaining('genel sorularını yanıtlayabilirim'), findsOneWidget);
      expect(find.byKey(const Key('onboarding-starter-2')), findsOneWidget);
      expect(find.bySemanticsLabel('Tamamlandı'), findsOneWidget);
      expect(backend.requests.where((r) => r.method == 'PUT'), isEmpty);
    });

    testWidgets('"I\'ll do this later" shows the regular empty state', (tester) async {
      final backend = newStudent();
      await pumpChat(tester, backend);
      await tapAndSettle(tester, find.byKey(const Key('onboarding-later')));
      expect(find.byKey(const Key('chat-onboarding')), findsNothing);
      expect(find.byKey(const Key('chat-empty')), findsOneWidget);
      expect(backend.requests.where((r) => r.method == 'PUT'), isEmpty);
    });

    testWidgets('typing a normal question at any step leaves onboarding', (tester) async {
      final backend = newStudent();
      await pumpChat(tester, backend);
      await tapAndSettle(tester, find.byKey(const Key('program-CS')));
      await tester.enterText(find.byKey(const Key('composer')), 'CS 300 ön koşulu ne?');
      await tester.pump();
      await tapAndSettle(tester, find.byKey(const Key('send')));
      expect(find.byKey(const Key('chat-onboarding')), findsNothing);
      expect(find.text('CS 300 ön koşulu ne?'), findsOneWidget);
      expect(askedQuestions(backend).single, contains('CS 300 ön koşulu ne?'));
      expect(backend.requests.where((r) => r.method == 'PUT'), isEmpty);
    });

    testWidgets('a complete profile skips onboarding', (tester) async {
      await pumpChat(tester, FakeBackend());
      expect(find.byKey(const Key('chat-onboarding')), findsNothing);
      expect(find.byKey(const Key('chat-empty')), findsOneWidget);
    });

    testWidgets('a program list that cannot load points to the profile and stops thinking', (tester) async {
      final backend = newStudent()..failCurricula = true;
      await pumpChat(tester, backend);
      expect(find.text('Program listesini şu an açamadım. Profil sayfasından da seçebilirsin.'), findsOneWidget);
      expect(find.byKey(const Key('program-unlisted')), findsNothing);
      expect(tester.hasRunningAnimations, isFalse);
      expect(find.byKey(const Key('onboarding-later')), findsOneWidget);
    });

    testWidgets('a failed save says so and offers the terms again', (tester) async {
      final backend = newStudent()..failProfileSave = true;
      await pumpChat(tester, backend);
      await answerProgramAndTerm(tester);
      expect(find.text('Bunu kaydedemedim. Tekrar dener misin?'), findsOneWidget);
      expect(find.text('Adım 2/3'), findsOneWidget);
      backend.failProfileSave = false;
      await tapAndSettle(tester, find.byKey(const Key('term-202401')));
      expect(find.text('Bunu kaydedemedim. Tekrar dener misin?'), findsNothing);
      expect(find.text('Adım 3/3'), findsOneWidget);
    });

    testWidgets('English mirrors the Turkish flow', (tester) async {
      await pumpChat(tester, newStudent(), locale: 'en');
      expect(find.text('Hi, Student! A few quick questions so my answers fit you.'), findsOneWidget);
      expect(find.text('Step 1 of 3'), findsOneWidget);
      expect(find.text("I'll do this later"), findsOneWidget);
      expect(find.text('Computer Science and Engineering'), findsOneWidget);
      expect(find.text('Economics'), findsOneWidget);
      await tapAndSettle(tester, find.byKey(const Key('program-ECON')));
      expect(find.text('Great. When did you start?'), findsOneWidget);
      expect(find.text('Fall 2025-2026'), findsOneWidget);
      await tapAndSettle(tester, find.byKey(const Key('term-202501')));
      expect(find.text('Add your transcript'), findsOneWidget);
      await tapAndSettle(tester, find.byKey(const Key('onboarding-skip')));
      expect(find.text('All set. You could start with one of these:'), findsOneWidget);
      expect(find.text("What's left until I graduate?"), findsOneWidget);
    });
  });

  group('chat onboarding accessibility', () {
    for (final dark in [false, true]) {
      final mode = dark ? 'dark' : 'light';

      testWidgets('options are labelled 48-dp buttons with readable text ($mode)', (tester) async {
        final handle = tester.ensureSemantics();
        await pumpChat(tester, newStudent(), dark: dark);
        final option = tester.getSemantics(find.byKey(const Key('program-CS')));
        expect(option, isSemantics(isButton: true, isEnabled: true, hasTapAction: true));
        expect(option.label, contains('Bilgisayar Bilimi ve Mühendisliği'));
        expect(find.bySemanticsLabel('Başlangıç'), findsOneWidget);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));

        await answerProgramAndTerm(tester);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        handle.dispose();
      });

      testWidgets('every step lays out at 1.3× text on a 360×740 phone ($mode)', (tester) async {
        await pumpChat(
          tester,
          newStudent(),
          dark: dark,
          size: const Size(360, 740),
          textScale: 1.3,
          picker: () async => (name: 'transcript.pdf', bytes: utf8.encode('%PDF')),
        );
        expect(tester.takeException(), isNull);
        await answerProgramAndTerm(tester);
        expect(tester.takeException(), isNull);
        await tapAndSettle(tester, find.byKey(const Key('onboarding-attach')));
        expect(find.text('3 dersini ekledim.'), findsOneWidget);
        for (var i = 0; i < 3; i++) {
          expect(tester.getSize(find.byKey(Key('onboarding-starter-$i'))).height, greaterThanOrEqualTo(48));
        }
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('under reduced motion nothing moves; turns only fade for `fast`', (tester) async {
      await pumpChat(tester, newStudent(), reducedMotion: true);
      await tapVisible(tester, find.byKey(const Key('program-CS')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 16)); // the scroll jump lands
      final question = find.text('Güzel. Hangi dönem başladın?');
      final early = tester.getRect(question);
      await tester.pump(AdvisuMotion.fast);
      expect(tester.getRect(question), early); // faded in place, no rise
      expect(tester.hasRunningAnimations, isFalse);
    });
  });
}

import 'dart:async';
import 'dart:convert';

import 'package:advisu_mobile/design/icons.dart';
import 'package:advisu_mobile/design/tokens.dart';
import 'package:advisu_mobile/main.dart';
import 'package:advisu_mobile/state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'support.dart';

Future<AppState> pumpApp(
  WidgetTester tester,
  FakeBackend backend, {
  Map<String, Object> prefs = const {},
}) async {
  tester.view.physicalSize = const Size(390 * 3, 844 * 3);
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues(prefs);
  final state = AppState(
    await SharedPreferences.getInstance(),
    httpClient: backend.client,
  );
  await tester.pumpWidget(AdvisuApp(state: state));
  await tester.pumpAndSettle();
  return state;
}

void main() {
  testWidgets(
    'signed-out users see the login screen and empty fields are rejected locally',
    (tester) async {
      final backend = FakeBackend();
      await pumpApp(tester, backend);

      expect(find.byKey(const Key('sign-in')), findsOneWidget);
      await tapVisible(tester, find.byKey(const Key('sign-in')));
      await tester.pump();

      expect(find.byKey(const Key('login-error')), findsOneWidget);
      expect(backend.requests, isEmpty);
    },
  );

  testWidgets('wrong credentials show an error and stay on the login screen', (
    tester,
  ) async {
    final backend = FakeBackend()..rejectLogin = true;
    await pumpApp(tester, backend);

    await signInWith(tester, 'student', 'nope');

    expect(
      find.text('E-posta ve şifre eşleşmiyor. Kontrol edip tekrar dene.'),
      findsOneWidget,
    );
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets(
    'signing in opens the four-tab shell and a starter gets a verified answer',
    (tester) async {
      final backend = FakeBackend();
      await pumpApp(tester, backend);

      await signInWith(tester, 'student', 'student');

      // One step for sign-in and sign-up, in the interface language.
      final continued = backend.requests.singleWhere(
        (r) => r.url.path == '/auth/continue',
      );
      expect(jsonDecode(continued.body), {
        'identifier': 'student',
        'password': 'student',
        'language': 'tr',
      });
      expect(
        backend.requests.where((r) => r.url.path == '/auth/login'),
        isEmpty,
      );
      expect(find.byType(NavigationDestination), findsNWidgets(4));
      expect(find.byKey(const Key('disclaimer')), findsOneWidget);
      expect(find.text('Merhaba, Student'), findsOneWidget);

      await tapVisible(tester, find.byKey(const Key('starter-0')));
      await tester.pumpAndSettle();

      expect(find.text('Mezuniyete ne kaldı?'), findsOneWidget);
      expect(find.text('Doğrulandı'), findsOneWidget);
      expect(find.text("CRN'leri kopyala"), findsOneWidget);
      // Chat streams over /ask/stream with the same multipart contract as /ask/.
      final asks = backend.requests.where((r) => r.url.path == '/ask/stream');
      expect(asks, hasLength(1));
      expect(
        asks.single.headers['content-type'],
        startsWith('multipart/form-data'),
      );
    },
  );

  testWidgets(
    'a pending reply lists the server pipeline steps, then collapses them into a disclosure',
    (tester) async {
      final gate = Completer<void>();
      final backend = FakeBackend()
        ..streamStatus = const [
          ('understand', 'active'),
          ('understand', 'done'),
          ('credits', 'active'),
          ('credits', 'done'),
        ]
        ..streamGateAt = 3
        ..streamGate = gate;
      await pumpApp(tester, backend, prefs: signedIn());

      await tapVisible(tester, find.byKey(const Key('starter-0')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      // While pending: the finished step is checked, the running step is a live region, and the
      // generic thinking line is replaced.
      final steps = find.byKey(const Key('chat-steps'));
      expect(steps, findsOneWidget);
      expect(find.text('Resmî veriler kontrol ediliyor…'), findsNothing);
      expect(find.text('Sorunu anlıyorum'), findsOneWidget);
      expect(find.text('Kredilerini hesaplıyorum'), findsOneWidget);
      expect(
        find.descendant(
          of: steps,
          matching: find.byWidgetPredicate(
            (w) => w is AdvisuIcon && w.icon == AdvisuIcons.check,
          ),
        ),
        findsOneWidget,
      );
      bool live(Widget w) => w is Semantics && w.properties.liveRegion == true;
      expect(
        find.ancestor(
          of: find.text('Kredilerini hesaplıyorum'),
          matching: find.byWidgetPredicate(live),
        ),
        findsOneWidget,
      );
      expect(
        find.ancestor(
          of: find.text('Sorunu anlıyorum'),
          matching: find.byWidgetPredicate(live),
        ),
        findsNothing,
      );

      gate.complete();
      await tester.pumpAndSettle();

      // Done: one collapsed line above the answer, expandable to the finished list.
      expect(find.text('Doğrulandı'), findsOneWidget);
      expect(find.text('2 adımda hazırlandı'), findsOneWidget);
      expect(find.text('Sorunu anlıyorum'), findsNothing);
      final toggle = find.byKey(const Key('steps-toggle'));
      expect(tester.getSize(toggle).height, greaterThanOrEqualTo(44));
      bool expanded(bool value) =>
          find
              .ancestor(
                of: toggle,
                matching: find.byWidgetPredicate(
                  (w) =>
                      w is Semantics &&
                      w.properties.button == true &&
                      w.properties.expanded == value,
                ),
              )
              .evaluate()
              .isNotEmpty;
      expect(expanded(false), isTrue);

      await tester.tap(toggle);
      await tester.pumpAndSettle();
      expect(expanded(true), isTrue);
      expect(find.text('Sorunu anlıyorum'), findsOneWidget);
      expect(find.text('Kredilerini hesaplıyorum'), findsOneWidget);
    },
  );

  testWidgets('under reduced motion pipeline steps appear in place', (
    tester,
  ) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue =
        const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    final gate = Completer<void>();
    final backend = FakeBackend()
      ..streamStatus = const [('understand', 'active'), ('understand', 'done')]
      ..streamGateAt = 1
      ..streamGate = gate;
    await pumpApp(tester, backend, prefs: signedIn());

    await tapVisible(tester, find.byKey(const Key('starter-0')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 16));
    final label = find.text('Sorunu anlıyorum');
    final early = tester.getRect(label);
    await tester.pump(AdvisuMotion.fast);
    expect(tester.getRect(label), early); // faded in place, no rise

    gate.complete();
    await tester.pumpAndSettle();
    expect(find.text('1 adımda hazırlandı'), findsOneWidget);
  });

  testWidgets('an expired stored token is discarded on launch', (tester) async {
    await pumpApp(tester, FakeBackend(), prefs: signedIn(expiresAt: 1000));
    expect(find.byKey(const Key('sign-in')), findsOneWidget);
  });

  testWidgets(
    'profile keeps program, term, year and account only; sign-out returns to login',
    (tester) async {
      final backend = FakeBackend();
      final state = await pumpApp(tester, backend, prefs: signedIn());

      await tester.tap(find.text('Profil'));
      await tester.pumpAndSettle();

      // Mirrors the web: no degree-audit card (graduation status is asked in the chat), no
      // audit request, no mono upper-case eyebrow.
      expect(find.byKey(const Key('audit-completed')), findsNothing);
      expect(find.textContaining('CS 395'), findsNothing);
      expect(backend.requests.where((r) => r.url.path.endsWith('/degree-audit')), isEmpty);
      expect(find.byKey(const Key('program')), findsOneWidget);
      expect(find.text('Müfredat'), findsOneWidget);
      expect(find.text('MÜFREDAT'), findsNothing);

      await tester.ensureVisible(find.byKey(const Key('sign-out')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('sign-out')));
      await tester.pumpAndSettle();

      expect(state.session, isNull);
      expect(find.byKey(const Key('sign-in')), findsOneWidget);
    },
  );

  testWidgets('interface language switches without touching the session', (
    tester,
  ) async {
    final state = await pumpApp(tester, FakeBackend(), prefs: signedIn());
    expect(find.text('Sohbet'), findsOneWidget);

    await state.setLocale('en');
    await tester.pumpAndSettle();

    expect(find.text('Chat'), findsOneWidget);
    expect(state.session, isNotNull);
  });

  testWidgets('a server-side 401 signs the user out', (tester) async {
    final prefs = signedIn();
    prefs['session'] = (prefs['session'] as String).replaceFirst(
      'token-1',
      'stale',
    );
    final state = await pumpApp(tester, FakeBackend(), prefs: prefs);
    await tester.pumpAndSettle();

    expect(state.session, isNull);
    expect(find.byKey(const Key('sign-in')), findsOneWidget);
  });

  testWidgets('while answering, send becomes a labelled Stop; Stop shows "Durduruldu"', (tester) async {
    final gate = Completer<void>();
    final backend = FakeBackend()
      ..streamStatus = const [('understand', 'active'), ('understand', 'done'), ('search', 'active')]
      ..streamGate = gate;
    await pumpApp(tester, backend, prefs: signedIn());

    await tapVisible(tester, find.byKey(const Key('starter-0')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    final stop = find.byKey(const Key('stop'));
    expect(stop, findsOneWidget);
    expect(find.descendant(of: stop, matching: find.text('Durdur')), findsOneWidget);
    expect(find.bySemanticsLabel('Yanıtı durdur'), findsOneWidget);
    expect(find.byKey(const Key('send')), findsNothing);

    await tester.tap(stop);
    await tester.pumpAndSettle();

    // The finished step keeps its tick, the running one closes neutrally, nothing claims an
    // answer was prepared.
    expect(find.text('Durduruldu'), findsOneWidget);
    expect(find.textContaining('adımda hazırlandı'), findsNothing);
    expect(find.text('Doğrulandı'), findsNothing);
    expect(find.byKey(const Key('stop')), findsNothing);
    expect(find.byKey(const Key('send')), findsOneWidget);
    await tester.tap(find.byKey(const Key('steps-toggle')));
    await tester.pumpAndSettle();
    expect(
      find.byWidgetPredicate((w) => w is AdvisuIcon && w.icon == AdvisuIcons.minus),
      findsWidgets,
    );
    expect(find.bySemanticsLabel(RegExp(r'Resmî kaynaklarda arıyorum \(tamamlanmadı\)')), findsOneWidget);
    gate.complete();
    await tester.pumpAndSettle();
    expect(find.text('Doğrulandı'), findsNothing); // the late rest of the stream is ignored
  });

  testWidgets('a provider failure ends the steps as "Yanıt hazırlanamadı", in plain language', (tester) async {
    final backend = FakeBackend()
      ..streamStatus = const [
        ('understand', 'active'),
        ('understand', 'done'),
        ('write', 'active'),
        ('write', 'incomplete'),
      ]
      ..streamAnswer = {
        'response': 'Şu an çok yoğunum, birkaç dakika sonra tekrar sorar mısın?',
        'intent': 'rate_limited',
        'error': true,
        'sources': <String>[],
        'confidence': {'status': 'provider_unavailable'},
      };
    await pumpApp(tester, backend, prefs: signedIn());

    await tapVisible(tester, find.byKey(const Key('starter-1')));
    await tester.pumpAndSettle();

    expect(find.text('Yanıt hazırlanamadı'), findsOneWidget);
    expect(find.textContaining('adımda hazırlandı'), findsNothing);
    expect(find.textContaining('Şu an çok yoğunum', findRichText: true), findsOneWidget);
  });

  testWidgets('a failure before any answer reads as plain language, never a status code', (tester) async {
    final backend = FakeBackend()
      ..streamStatus = const [('understand', 'active')]
      ..streamErrorCode = 'http_503';
    await pumpApp(tester, backend, prefs: signedIn());

    await tapVisible(tester, find.byKey(const Key('starter-1')));
    await tester.pumpAndSettle();

    expect(find.textContaining('Şu an çok yoğunum', findRichText: true), findsOneWidget);
    expect(find.textContaining('503', findRichText: true), findsNothing);
    expect(find.text('Yanıt hazırlanamadı'), findsOneWidget);
  });
}

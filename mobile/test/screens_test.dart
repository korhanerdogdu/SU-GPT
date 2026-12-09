import 'package:advisu_mobile/api.dart';
import 'package:advisu_mobile/design/theme.dart';
import 'package:advisu_mobile/main.dart';
import 'package:advisu_mobile/state.dart';
import 'package:advisu_mobile/widgets/logo.dart';
import 'package:advisu_mobile/widgets/usage_meter.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'support.dart';

/// Pumps the app at a phone size with optional text scale, theme and reduced motion.
Future<AppState> pumpConfigured(
  WidgetTester tester,
  FakeBackend backend, {
  Map<String, Object> prefs = const {},
  Size size = const Size(390, 844),
  double textScale = 1,
  bool reducedMotion = false,
  bool settle = true,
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
  SharedPreferences.setMockInitialValues(prefs);
  final state = AppState(await SharedPreferences.getInstance(), httpClient: backend.client);
  await tester.pumpWidget(AdvisuApp(state: state));
  if (settle) await tester.pumpAndSettle();
  return state;
}

Future<void> openTab(WidgetTester tester, String label) async {
  await tester.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text(label)));
  await tester.pumpAndSettle();
}

void main() {
  group('login', () {
    testWidgets('is branded: hero illustration, labelled mark, promise and demo shortcut', (tester) async {
      final handle = tester.ensureSemantics();
      final backend = FakeBackend();
      await pumpConfigured(tester, backend);

      final hero = find.byWidgetPredicate(
        (w) => w is Image && w.image is AssetImage && (w.image as AssetImage).assetName.endsWith('hero-path-crop.webp'),
      );
      expect(hero, findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('adviSU — Sabancı')), findsOneWidget);
      expect(find.byType(BrandMark), findsOneWidget);

      await tapVisible(tester, find.byKey(const Key('demo-fill')));
      await tester.pump();
      await tapVisible(tester, find.byKey(const Key('sign-in')));
      await tester.pumpAndSettle();
      expect(find.byType(NavigationBar), findsOneWidget);
      handle.dispose();
    });

    testWidgets('the sign-in button is above the fold on a 390×844 phone', (tester) async {
      await pumpConfigured(tester, FakeBackend());
      final button = tester.getRect(find.byKey(const Key('sign-in')));
      expect(button.bottom, lessThanOrEqualTo(844));
    });

    testWidgets('password visibility toggles and the language switch relabels the form', (tester) async {
      final state = await pumpConfigured(tester, FakeBackend());
      expect(find.byTooltip('Şifreyi göster'), findsOneWidget);
      await tapVisible(tester, find.byTooltip('Şifreyi göster'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Şifreyi gizle'), findsOneWidget);

      await tapVisible(tester, find.byKey(const Key('locale-toggle')));
      await tester.pumpAndSettle();
      expect(state.locale, 'en');
      expect(find.text('Welcome to adviSU'), findsOneWidget);
      expect(find.text('Continue'), findsOneWidget);
    });

    testWidgets('the mark intro runs once and settles; reduced motion draws it at rest', (tester) async {
      await pumpConfigured(tester, FakeBackend(), settle: false);
      await tester.pump(const Duration(milliseconds: 100));
      expect(tester.hasRunningAnimations, isTrue);
      await tester.pumpAndSettle();
      expect(tester.hasRunningAnimations, isFalse);

      await tester.pumpWidget(const SizedBox());
      await pumpConfigured(tester, FakeBackend(), reducedMotion: true, settle: false);
      await tester.pump();
      expect(tester.hasRunningAnimations, isFalse);
    });
  });

  group('chat', () {
    testWidgets('empty state shows the spot illustration, greeting, starters and the usage meter', (tester) async {
      final handle = tester.ensureSemantics();
      await pumpConfigured(tester, FakeBackend(), prefs: signedIn());

      final spot = find.byWidgetPredicate(
        (w) => w is Image && w.image is AssetImage && (w.image as AssetImage).assetName.endsWith('spot-chat.webp'),
      );
      expect(spot, findsOneWidget);
      expect(find.text('Merhaba, Student'), findsOneWidget);
      for (var i = 0; i < 4; i++) {
        expect(find.byKey(Key('starter-$i')), findsOneWidget);
      }
      expect(find.text('199/200', findRichText: true), findsOneWidget);
      final meter = tester.getSemantics(find.byKey(const Key('usage-meter')));
      expect(meter.label, 'Günlük soru hakkı');
      expect(meter.value, 'Bugün 199/200 soru hakkın kaldı');
      handle.dispose();
    });

    testWidgets('answers stream in, then show the verified badge, CRN copy and sources', (tester) async {
      final backend = FakeBackend();
      await pumpConfigured(tester, backend, prefs: signedIn());

      await tester.enterText(find.byKey(const Key('composer')), 'Mezuniyet durumum ne?');
      await tester.pump();
      await tester.tap(find.byKey(const Key('send')));
      await tester.pumpAndSettle();

      expect(find.text('Mezuniyet durumum ne?'), findsOneWidget);
      expect(find.text('Doğrulandı'), findsOneWidget);
      expect(find.text("CRN'leri kopyala"), findsOneWidget);
      expect(find.textContaining('69/125 SU', findRichText: true), findsOneWidget);
      // Sources sit in the steps disclosure, in plain language, never as file paths.
      expect(find.text('2 kaynaktan yararlandım'), findsOneWidget);
      expect(find.text('Sabancı ders kataloğu'), findsNothing);
      await tapVisible(tester, find.byKey(const Key('steps-toggle')));
      await tester.pumpAndSettle();
      expect(find.text('Yararlandığım kaynaklar'), findsOneWidget);
      expect(find.text('CS mezuniyet koşulları (2022-2023 girişliler)'), findsOneWidget);
      expect(find.text('Sabancı ders kataloğu'), findsOneWidget);
      expect(find.textContaining('.jsonl'), findsNothing);
      // The send button is disabled again for an empty composer.
      expect(tester.widget<IconButton>(find.byKey(const Key('send'))).onPressed, isNull);
    });

    testWidgets('an exhausted allowance is explained in the thread', (tester) async {
      final backend = FakeBackend()..askStatus = 429;
      await pumpConfigured(tester, backend, prefs: signedIn());
      await tapVisible(tester, find.byKey(const Key('starter-1')));
      await tester.pumpAndSettle();
      expect(find.text('Bugünkü soru hakkın doldu.', findRichText: true), findsOneWidget);
    });
  });

  group('usage meter', () {
    Widget host(Usage usage) {
      SharedPreferences.setMockInitialValues({});
      return FutureBuilder(
        future: SharedPreferences.getInstance(),
        builder: (context, snapshot) => snapshot.hasData
            ? AppScope(
                state: AppState(snapshot.data!),
                child: MaterialApp(
                  theme: buildTheme(Brightness.light),
                  home: Scaffold(body: Center(child: UsageMeter(usage: usage))),
                ),
              )
            : const SizedBox(),
      );
    }

    test('levels follow the web thresholds', () {
      expect(usageLevel(Usage(limit: 20, remaining: 12, exempt: false)), UsageLevel.ok);
      expect(usageLevel(Usage(limit: 20, remaining: 5, exempt: false)), UsageLevel.warn);
      expect(usageLevel(Usage(limit: 20, remaining: 0, exempt: false)), UsageLevel.critical);
    });

    testWidgets('critical state reads as "used up" and exempt users see nothing', (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(host(Usage(limit: 20, remaining: 0, exempt: false)));
      await tester.pumpAndSettle();
      expect(tester.getSemantics(find.byKey(const Key('usage-meter'))).value, 'Bugünkü soru hakkın doldu.');
      expect(tester.getSize(find.byKey(const Key('usage-meter'))).height, greaterThanOrEqualTo(48));

      await tester.pumpWidget(host(Usage(limit: 20, remaining: 20, exempt: true)));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('usage-meter')), findsNothing);
      handle.dispose();
    });
  });

  group('accessibility', () {
    for (final dark in [false, true]) {
      testWidgets('every screen lays out at 1.3× text on a 360×740 phone (${dark ? 'dark' : 'light'})', (tester) async {
        final prefs = {...signedIn(), 'theme': dark ? 'dark' : 'light'};
        await pumpConfigured(tester, FakeBackend(), size: const Size(360, 740), textScale: 1.3);
        // Signed out: login.
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox());

        final state = await pumpConfigured(
          tester,
          FakeBackend(),
          prefs: prefs,
          size: const Size(360, 740),
          textScale: 1.3,
        );
        expect(Theme.of(tester.element(find.byType(NavigationBar))).brightness, dark ? Brightness.dark : Brightness.light);
        await tapVisible(tester, find.byKey(const Key('starter-0')));
        await tester.pumpAndSettle();
        await openTab(tester, 'Program');
        await tapVisible(tester, find.byKey(const Key('build-schedule')));
        await tester.pumpAndSettle();
        await openTab(tester, 'Dersler');
        await openTab(tester, 'Profil');
        await state.setLocale('en');
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('login and chat meet the Android tap-target and labelled-target guidelines', (tester) async {
      final handle = tester.ensureSemantics();
      await pumpConfigured(tester, FakeBackend());
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));

      await tester.pumpWidget(const SizedBox());
      await pumpConfigured(tester, FakeBackend(), prefs: signedIn());
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      handle.dispose();
    });

    testWidgets('rendered text on login and chat meets the contrast guideline', (tester) async {
      final handle = tester.ensureSemantics();
      await pumpConfigured(tester, FakeBackend());
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      await tester.pumpWidget(const SizedBox());
      await pumpConfigured(tester, FakeBackend(), prefs: {...signedIn(), 'theme': 'dark'});
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      handle.dispose();
    });
  });
}

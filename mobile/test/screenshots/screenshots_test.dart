// Renders documentation screenshots of every screen against the fake backend.
//
//   ADVISU_SCREENSHOTS=1 flutter test test/screenshots --update-goldens
//
// Skipped in the normal `flutter test` run: pixels depend on locally available fonts, so these
// images document the design rather than act as regression goldens. Roboto (bundled with the
// Flutter SDK) stands in for the platform text face; a monospace system font stands in for the
// mono role when present.
import 'dart:io';

import 'package:advisu_mobile/main.dart';
import 'package:advisu_mobile/state.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../support.dart';

final _enabled = Platform.environment.containsKey('ADVISU_SCREENSHOTS');

Future<void> _loadFonts() async {
  final flutterRoot = Platform.environment['FLUTTER_ROOT'] ?? '';
  final roboto = Directory('$flutterRoot/bin/cache/artifacts/material_fonts');
  final files = roboto.existsSync()
      ? roboto
            .listSync()
            .whereType<File>()
            .where((f) => f.path.endsWith('.ttf') && f.path.contains('Roboto-') && !f.path.contains('Italic'))
            .toList()
      : <File>[];
  for (final family in ['Inter', 'Bricolage Grotesque', 'Roboto', 'ui-sans-serif', 'system-ui', 'sans-serif']) {
    final loader = FontLoader(family);
    for (final file in files) {
      loader.addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())));
    }
    await loader.load();
  }
  for (final path in ['/System/Library/Fonts/SFNSMono.ttf', '/System/Library/Fonts/Menlo.ttc']) {
    final file = File(path);
    if (!file.existsSync() || path.endsWith('.ttc')) continue;
    for (final family in ['IBM Plex Mono', 'ui-monospace', 'monospace']) {
      await (FontLoader(family)..addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())))).load();
    }
    break;
  }
}

Future<void> _precacheImages(WidgetTester tester) async {
  await tester.runAsync(() async {
    for (final element in find.byType(Image).evaluate()) {
      await precacheImage((element.widget as Image).image, element);
    }
  });
  await tester.pumpAndSettle();
}

Future<void> _pump(
  WidgetTester tester, {
  Map<String, Object> prefs = const {},
  bool dark = false,
  FakeBackend? backend,
}) async {
  tester.view.physicalSize = const Size(390 * 2, 844 * 2);
  tester.view.devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  SharedPreferences.setMockInitialValues({...prefs, 'theme': dark ? 'dark' : 'light'});
  final state = AppState(await SharedPreferences.getInstance(), httpClient: (backend ?? FakeBackend()).client);
  await tester.pumpWidget(AdvisuApp(state: state));
  await tester.pumpAndSettle();
  await _precacheImages(tester);
}

Future<void> _shot(WidgetTester tester, String name) =>
    expectLater(find.byType(AdvisuApp), matchesGoldenFile('goldens/$name.png'));

Future<void> _tab(WidgetTester tester, String label) async {
  await tester.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text(label)));
  await tester.pumpAndSettle();
  await _precacheImages(tester);
}

void main() {
  setUpAll(() async {
    if (_enabled) await _loadFonts();
  });

  for (final dark in [false, true]) {
    final suffix = dark ? 'dark' : 'light';

    testWidgets('login ($suffix)', skip: !_enabled, (tester) async {
      await _pump(tester, dark: dark);
      await _shot(tester, '01_login_$suffix');
    });

    testWidgets('chat empty state ($suffix)', skip: !_enabled, (tester) async {
      await _pump(tester, prefs: signedIn(), dark: dark);
      await _shot(tester, '02_chat_empty_$suffix');
    });

    testWidgets('chat answer ($suffix)', skip: !_enabled, (tester) async {
      await _pump(tester, prefs: signedIn(), dark: dark);
      await tapVisible(tester, find.byKey(const Key('starter-0')));
      await tester.pumpAndSettle();
      await tapVisible(tester, find.byKey(const Key('sources-toggle')));
      await tester.pumpAndSettle();
      await _shot(tester, '03_chat_answer_$suffix');
    });

    testWidgets('schedule ($suffix)', skip: !_enabled, (tester) async {
      await _pump(tester, prefs: signedIn(), dark: dark);
      await _tab(tester, 'Program');
      await tapVisible(tester, find.byKey(const Key('build-schedule')));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(Scrollable).last, const Offset(0, 400));
      await tester.pumpAndSettle();
      await _shot(tester, '04_schedule_$suffix');
    });

    testWidgets('courses ($suffix)', skip: !_enabled, (tester) async {
      await _pump(tester, prefs: signedIn(), dark: dark);
      await _tab(tester, 'Dersler');
      await _shot(tester, '05_courses_$suffix');
    });

    testWidgets('chat onboarding ($suffix)', skip: !_enabled, (tester) async {
      // A new student: no program or entry term yet, eleven programs in the registry.
      final backend = FakeBackend()
        ..profileComplete = false
        ..majors = [
          for (final program in ['BIO', 'CS', 'DSA', 'ECON', 'EE', 'IE', 'MAN', 'MAT', 'ME', 'PSIR', 'PSY'])
            {
              'program': program,
              'degree_code': 'BS$program',
              'program_name': program,
              'curriculum_term': '202401',
              'admit_term_label': 'Fall 2024-2025',
            },
        ];
      await _pump(tester, prefs: signedIn(), dark: dark, backend: backend);
      await _shot(tester, '07_onboarding_$suffix');
    });

    testWidgets('profile ($suffix)', skip: !_enabled, (tester) async {
      await _pump(tester, prefs: signedIn(), dark: dark);
      await _tab(tester, 'Profil');
      await _shot(tester, '06_profile_$suffix');
    });
  }
}

import 'dart:convert';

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

      expect(find.text('Mezuniyet durumumu hesapla'), findsOneWidget);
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

  testWidgets('an expired stored token is discarded on launch', (tester) async {
    await pumpApp(tester, FakeBackend(), prefs: signedIn(expiresAt: 1000));
    expect(find.byKey(const Key('sign-in')), findsOneWidget);
  });

  testWidgets(
    'profile tab renders the server-computed audit and sign-out returns to login',
    (tester) async {
      final state = await pumpApp(tester, FakeBackend(), prefs: signedIn());

      await tester.tap(find.text('Profil'));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('audit-completed')), findsOneWidget);
      expect(
        tester.widget<Text>(find.byKey(const Key('audit-completed'))).data,
        '69',
      );
      expect(find.textContaining('CS 395'), findsOneWidget);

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
}

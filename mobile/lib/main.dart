import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'screens/home.dart';
import 'screens/login.dart';
import 'state.dart';
import 'design/theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(AdvisuApp(state: AppState(await SharedPreferences.getInstance())));
}

class AdvisuApp extends StatelessWidget {
  const AdvisuApp({super.key, required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: state,
      child: Builder(
        builder: (context) {
          final app = AppScope.of(context);
          return MaterialApp(
            title: 'adviSU',
            debugShowCheckedModeBanner: false,
            theme: buildTheme(Brightness.light),
            darkTheme: buildTheme(Brightness.dark),
            themeMode: app.themeMode,
            home: app.session == null
                ? const LoginScreen()
                : const HomeScreen(),
          );
        },
      ),
    );
  }
}

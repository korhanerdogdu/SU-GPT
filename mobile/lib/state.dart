// A private field cannot be an initializing formal of a named parameter.
// ignore_for_file: prefer_initializing_formals
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'l10n.dart';
import 'pdf_picker.dart';

const defaultApiUrl = String.fromEnvironment(
  'API_URL',
  defaultValue: 'http://127.0.0.1:8000',
);

/// App-wide state: session, interface locale, theme and server address. Persisted locally;
/// the token is dropped as soon as it expires or the server rejects it.
class AppState extends ChangeNotifier {
  AppState(this._prefs, {http.Client? httpClient, PdfPicker? pickPdf})
    : _httpClient = httpClient,
      pickPdf = pickPdf ?? pickPdfFromDevice {
    locale = _prefs.getString('locale') ?? 'tr';
    themeMode = ThemeMode.values.firstWhere(
      (mode) => mode.name == _prefs.getString('theme'),
      orElse: () => ThemeMode.system,
    );
    apiUrl = _prefs.getString('apiUrl') ?? defaultApiUrl;
    final raw = _prefs.getString('session');
    if (raw != null) {
      try {
        final stored = Session.fromJson(
          Map<String, dynamic>.from(jsonDecode(raw) as Map),
        );
        if (!stored.isExpired) session = stored;
      } catch (_) {
        // Corrupt storage is treated as signed out.
      }
    }
    _rebuildClient();
  }

  final SharedPreferences _prefs;
  final http.Client? _httpClient;

  /// Chooses a transcript PDF on the device (the platform picker unless a test injects one).
  final PdfPicker pickPdf;

  /// Bumped when profile or course history changed outside the screen that shows it (the chat
  /// onboarding), so the Profile and Courses tabs reload instead of showing stale data.
  int academicDataRevision = 0;

  late String locale;
  late ThemeMode themeMode;
  late String apiUrl;
  Session? session;
  late ApiClient api;

  String t(String key, [Map<String, Object> values = const {}]) =>
      translate(locale, key, values);

  void _rebuildClient() => api = ApiClient(
    baseUrl: apiUrl,
    client: _httpClient,
    token: session?.token,
  );

  Future<void> signIn(String username, String password) async {
    session = await api.login(username, password);
    await _prefs.setString('session', jsonEncode(session!.toJson()));
    notifyListeners();
  }

  /// Unified sign-in/sign-up. Returns true when the account was just created.
  Future<bool> continueWithEmail(String identifier, String password) async {
    final result = await api.continueWithEmail(
      identifier,
      password,
      language: locale,
    );
    session = result.session;
    await _prefs.setString('session', jsonEncode(session!.toJson()));
    await _prefs.setString('lastIdentifier', result.session.username);
    notifyListeners();
    return result.created;
  }

  void academicDataChanged() {
    academicDataRevision++;
    notifyListeners();
  }

  /// The address that last signed in on this device, to pre-fill the form.
  String get lastIdentifier => _prefs.getString('lastIdentifier') ?? '';

  Future<void> signOut() async {
    session = null;
    api.token = null;
    await _prefs.remove('session');
    notifyListeners();
  }

  /// Call from any screen that catches an [ApiException]; signs out on an expired token.
  bool handleAuthFailure(Object error) {
    if (error is ApiException && error.status == 401) {
      signOut();
      return true;
    }
    return false;
  }

  Future<void> setLocale(String next) async {
    locale = next;
    await _prefs.setString('locale', next);
    notifyListeners();
  }

  Future<void> setThemeMode(ThemeMode next) async {
    themeMode = next;
    await _prefs.setString('theme', next.name);
    notifyListeners();
  }

  Future<void> setApiUrl(String next) async {
    apiUrl = next.trim().replaceAll(RegExp(r'/+$'), '');
    await _prefs.setString('apiUrl', apiUrl);
    _rebuildClient();
    notifyListeners();
  }
}

/// Makes [AppState] available to the widget tree and rebuilds dependants on change.
class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child})
    : super(notifier: state);

  static AppState of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;

  static AppState? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppScope>()?.notifier;
}

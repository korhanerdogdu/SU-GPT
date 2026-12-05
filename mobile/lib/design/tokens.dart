// GENERATED FILE - DO NOT EDIT BY HAND.
// Source: frontend/src/design/tokens.json (version 2026.12.0).
// Regenerate from mobile/: dart run tool/gen_tokens.dart
// ignore_for_file: constant_identifier_names

import 'package:flutter/widgets.dart';

const String tokensVersion = '2026.12.0';

/// Raw brand ramps. Prefer the semantic [AdvisuColors] roles in widgets.
abstract final class AdvisuPalette {
  static const Color blue50 = Color(0xFFEEF5FC);
  static const Color blue100 = Color(0xFFD8E7F7);
  static const Color blue200 = Color(0xFFB3CFEF);
  static const Color blue300 = Color(0xFF82B0E3);
  static const Color blue400 = Color(0xFF4D8DD5);
  static const Color blue500 = Color(0xFF2470C2);
  static const Color blue600 = Color(0xFF0B5BAD);
  static const Color blue700 = Color(0xFF004B93);
  static const Color blue800 = Color(0xFF003B73);
  static const Color blue900 = Color(0xFF062C55);
  static const Color blue950 = Color(0xFF081A33);
  static const Color amber50 = Color(0xFFFFF8EB);
  static const Color amber100 = Color(0xFFFEEBC8);
  static const Color amber200 = Color(0xFFFDD58C);
  static const Color amber300 = Color(0xFFFCC566);
  static const Color amber400 = Color(0xFFF6A823);
  static const Color amber500 = Color(0xFFE08E0B);
  static const Color amber600 = Color(0xFFB86F06);
  static const Color amber700 = Color(0xFF8F5309);
  static const Color amber800 = Color(0xFF6E410D);
  static const Color amber900 = Color(0xFF4F2F0E);
  static const Color teal50 = Color(0xFFEDFAF8);
  static const Color teal100 = Color(0xFFCDF1EC);
  static const Color teal200 = Color(0xFF9CE2DA);
  static const Color teal300 = Color(0xFF6FD6CD);
  static const Color teal400 = Color(0xFF3CC0B6);
  static const Color teal500 = Color(0xFF1F948C);
  static const Color teal600 = Color(0xFF167770);
  static const Color teal700 = Color(0xFF145F5A);
  static const Color teal800 = Color(0xFF134C48);
  static const Color teal900 = Color(0xFF0F3A37);
  static const Color ink0 = Color(0xFFFFFFFF);
  static const Color ink25 = Color(0xFFFAFBFD);
  static const Color ink50 = Color(0xFFF4F7FB);
  static const Color ink100 = Color(0xFFEAF0F7);
  static const Color ink200 = Color(0xFFD9E2EE);
  static const Color ink300 = Color(0xFFBCC9DA);
  static const Color ink400 = Color(0xFF8C9DB5);
  static const Color ink500 = Color(0xFF64748D);
  static const Color ink600 = Color(0xFF4A5970);
  static const Color ink700 = Color(0xFF344257);
  static const Color ink800 = Color(0xFF1F2B3D);
  static const Color ink850 = Color(0xFF13233A);
  static const Color ink900 = Color(0xFF0D1A2C);
  static const Color ink950 = Color(0xFF07111F);
  static const Color ink1000 = Color(0xFF050C17);
  static const Color red100 = Color(0xFFFBE3E3);
  static const Color red300 = Color(0xFFF59A9A);
  static const Color red500 = Color(0xFFD94444);
  static const Color red600 = Color(0xFFC62F2F);
  static const Color red700 = Color(0xFFB42E2E);
  static const Color green100 = Color(0xFFDDF3E7);
  static const Color green300 = Color(0xFF5FD39B);
  static const Color green600 = Color(0xFF1E7F4F);
  static const Color green700 = Color(0xFF17663F);
}

/// Semantic colour roles. One instance per theme; read through `context.advisu`.
@immutable
class AdvisuColors {
  const AdvisuColors({
    required this.background,
    required this.foreground,
    required this.foregroundMuted,
    required this.surface,
    required this.surfaceRaised,
    required this.surfaceSunken,
    required this.border,
    required this.borderStrong,
    required this.input,
    required this.ring,
    required this.primary,
    required this.onPrimary,
    required this.primaryEmphasis,
    required this.primarySubtle,
    required this.accent,
    required this.onAccent,
    required this.accentEmphasis,
    required this.accentSubtle,
    required this.secondary,
    required this.onSecondary,
    required this.secondaryEmphasis,
    required this.secondarySubtle,
    required this.success,
    required this.onSuccess,
    required this.warning,
    required this.onWarning,
    required this.danger,
    required this.onDanger,
    required this.dangerEmphasis,
    required this.shell,
    required this.onShell,
    required this.onShellMuted,
    required this.shellBorder,
    required this.night,
    required this.markLeafA,
    required this.markLeafB,
    required this.markCap,
  });
  final Color background;
  final Color foreground;
  final Color foregroundMuted;
  final Color surface;
  final Color surfaceRaised;
  final Color surfaceSunken;
  final Color border;
  final Color borderStrong;
  final Color input;
  final Color ring;
  final Color primary;
  final Color onPrimary;
  final Color primaryEmphasis;
  final Color primarySubtle;
  final Color accent;
  final Color onAccent;
  final Color accentEmphasis;
  final Color accentSubtle;
  final Color secondary;
  final Color onSecondary;
  final Color secondaryEmphasis;
  final Color secondarySubtle;
  final Color success;
  final Color onSuccess;
  final Color warning;
  final Color onWarning;
  final Color danger;
  final Color onDanger;
  final Color dangerEmphasis;
  final Color shell;
  final Color onShell;
  final Color onShellMuted;
  final Color shellBorder;
  final Color night;
  final Color markLeafA;
  final Color markLeafB;
  final Color markCap;

  static const light = AdvisuColors(
    background: Color(0xFFF4F7FB),
    foreground: Color(0xFF0F1A2A),
    foregroundMuted: Color(0xFF4A5970),
    surface: Color(0xFFFFFFFF),
    surfaceRaised: Color(0xFFFFFFFF),
    surfaceSunken: Color(0xFFEAF0F7),
    border: Color(0xFFD9E2EE),
    borderStrong: Color(0xFFBCC9DA),
    input: Color(0xFFD9E2EE),
    ring: Color(0xFF2470C2),
    primary: Color(0xFF004B93),
    onPrimary: Color(0xFFFFFFFF),
    primaryEmphasis: Color(0xFF004B93),
    primarySubtle: Color(0xFFEEF5FC),
    accent: Color(0xFFF6A823),
    onAccent: Color(0xFF081A33),
    accentEmphasis: Color(0xFF8F5309),
    accentSubtle: Color(0xFFFFF8EB),
    secondary: Color(0xFF1F948C),
    onSecondary: Color(0xFF081A33),
    secondaryEmphasis: Color(0xFF145F5A),
    secondarySubtle: Color(0xFFEDFAF8),
    success: Color(0xFF1E7F4F),
    onSuccess: Color(0xFFFFFFFF),
    warning: Color(0xFF9A5B06),
    onWarning: Color(0xFFFFFFFF),
    danger: Color(0xFFC62F2F),
    onDanger: Color(0xFFFFFFFF),
    dangerEmphasis: Color(0xFFC62F2F),
    shell: Color(0xFF081A33),
    onShell: Color(0xFFFFFFFF),
    onShellMuted: Color(0xFF9DB0CB),
    shellBorder: Color(0xFF16294A),
    night: Color(0xFF081A33),
    markLeafA: Color(0xFF004B93),
    markLeafB: Color(0xFF2470C2),
    markCap: Color(0xFFF6A823),
  );

  static const dark = AdvisuColors(
    background: Color(0xFF07111F),
    foreground: Color(0xFFEEF3FA),
    foregroundMuted: Color(0xFFA9B8CC),
    surface: Color(0xFF0D1A2C),
    surfaceRaised: Color(0xFF13233A),
    surfaceSunken: Color(0xFF13233A),
    border: Color(0xFF1E2F47),
    borderStrong: Color(0xFF2C4160),
    input: Color(0xFF1E2F47),
    ring: Color(0xFF6AA6F0),
    primary: Color(0xFF1466D6),
    onPrimary: Color(0xFFFFFFFF),
    primaryEmphasis: Color(0xFF8DBBF5),
    primarySubtle: Color(0xFF0E2340),
    accent: Color(0xFFFBB53D),
    onAccent: Color(0xFF081A33),
    accentEmphasis: Color(0xFFFCC566),
    accentSubtle: Color(0xFF2A2112),
    secondary: Color(0xFF3CC0B6),
    onSecondary: Color(0xFF081A33),
    secondaryEmphasis: Color(0xFF6FD6CD),
    secondarySubtle: Color(0xFF0E2B2E),
    success: Color(0xFF5FD39B),
    onSuccess: Color(0xFF081A33),
    warning: Color(0xFFF4BE5C),
    onWarning: Color(0xFF081A33),
    danger: Color(0xFFC53A3A),
    onDanger: Color(0xFFFFFFFF),
    dangerEmphasis: Color(0xFFF59A9A),
    shell: Color(0xFF050C17),
    onShell: Color(0xFFFFFFFF),
    onShellMuted: Color(0xFF9DB0CB),
    shellBorder: Color(0xFF14233A),
    night: Color(0xFF081A33),
    markLeafA: Color(0xFF4D8DD5),
    markLeafB: Color(0xFFB3CFEF),
    markCap: Color(0xFFFBB53D),
  );

  static AdvisuColors lerp(AdvisuColors a, AdvisuColors b, double t) => AdvisuColors(
    background: Color.lerp(a.background, b.background, t)!,
    foreground: Color.lerp(a.foreground, b.foreground, t)!,
    foregroundMuted: Color.lerp(a.foregroundMuted, b.foregroundMuted, t)!,
    surface: Color.lerp(a.surface, b.surface, t)!,
    surfaceRaised: Color.lerp(a.surfaceRaised, b.surfaceRaised, t)!,
    surfaceSunken: Color.lerp(a.surfaceSunken, b.surfaceSunken, t)!,
    border: Color.lerp(a.border, b.border, t)!,
    borderStrong: Color.lerp(a.borderStrong, b.borderStrong, t)!,
    input: Color.lerp(a.input, b.input, t)!,
    ring: Color.lerp(a.ring, b.ring, t)!,
    primary: Color.lerp(a.primary, b.primary, t)!,
    onPrimary: Color.lerp(a.onPrimary, b.onPrimary, t)!,
    primaryEmphasis: Color.lerp(a.primaryEmphasis, b.primaryEmphasis, t)!,
    primarySubtle: Color.lerp(a.primarySubtle, b.primarySubtle, t)!,
    accent: Color.lerp(a.accent, b.accent, t)!,
    onAccent: Color.lerp(a.onAccent, b.onAccent, t)!,
    accentEmphasis: Color.lerp(a.accentEmphasis, b.accentEmphasis, t)!,
    accentSubtle: Color.lerp(a.accentSubtle, b.accentSubtle, t)!,
    secondary: Color.lerp(a.secondary, b.secondary, t)!,
    onSecondary: Color.lerp(a.onSecondary, b.onSecondary, t)!,
    secondaryEmphasis: Color.lerp(a.secondaryEmphasis, b.secondaryEmphasis, t)!,
    secondarySubtle: Color.lerp(a.secondarySubtle, b.secondarySubtle, t)!,
    success: Color.lerp(a.success, b.success, t)!,
    onSuccess: Color.lerp(a.onSuccess, b.onSuccess, t)!,
    warning: Color.lerp(a.warning, b.warning, t)!,
    onWarning: Color.lerp(a.onWarning, b.onWarning, t)!,
    danger: Color.lerp(a.danger, b.danger, t)!,
    onDanger: Color.lerp(a.onDanger, b.onDanger, t)!,
    dangerEmphasis: Color.lerp(a.dangerEmphasis, b.dangerEmphasis, t)!,
    shell: Color.lerp(a.shell, b.shell, t)!,
    onShell: Color.lerp(a.onShell, b.onShell, t)!,
    onShellMuted: Color.lerp(a.onShellMuted, b.onShellMuted, t)!,
    shellBorder: Color.lerp(a.shellBorder, b.shellBorder, t)!,
    night: Color.lerp(a.night, b.night, t)!,
    markLeafA: Color.lerp(a.markLeafA, b.markLeafA, t)!,
    markLeafB: Color.lerp(a.markLeafB, b.markLeafB, t)!,
    markCap: Color.lerp(a.markCap, b.markCap, t)!,
  );
}

/// The mark and type on the night tile, identical in both themes.
abstract final class AdvisuInverse {
  static const Color markLeafA = Color(0xFFFFFFFF);
  static const Color markLeafB = Color(0xFF82B0E3);
  static const Color markCap = Color(0xFFF6A823);
  static const Color foreground = Color(0xFFFFFFFF);
  static const Color foregroundMuted = Color(0xFF9DB0CB);
}

/// Course blocks on the weekly grid. Fixed in both themes; white text passes AA (>= 5.9:1) on every fill.
abstract final class AdvisuCategorical {
  static const Color onFill = Color(0xFFFFFFFF);
  static const Color conflict = Color(0xFFB42E2E);
  static const List<Color> values = [
    Color(0xFF1F5FAE),
    Color(0xFF146F69),
    Color(0xFF5B45B0),
    Color(0xFF8A3B8F),
    Color(0xFFA4471E),
    Color(0xFF3D6B2A),
  ];
}

/// Type scale. Sizes and line heights in logical px; tracking converted from em.
/// Families are named for platforms that have them installed; otherwise the platform
/// font is used at the same size, weight and tracking (no runtime font download).
/// Styles marked `case: upper` in the tokens are upper-cased by the widget that uses them.
abstract final class AdvisuType {
  static const String displayFamily = 'Bricolage Grotesque';
  static const List<String> displayFallback = ['ui-sans-serif', 'system-ui', 'sans-serif'];
  static const String textFamily = 'Inter';
  static const List<String> textFallback = ['ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'];
  static const String monoFamily = 'IBM Plex Mono';
  static const List<String> monoFallback = ['ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'];
  static const TextStyle displayXl = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 72.0, height: 1.0, letterSpacing: -3.24, fontWeight: FontWeight.w800);
  static const TextStyle displayLg = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 56.0, height: 1.0357, letterSpacing: -2.24, fontWeight: FontWeight.w800);
  static const TextStyle displayMd = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 44.0, height: 1.0909, letterSpacing: -1.54, fontWeight: FontWeight.w800);
  static const TextStyle displaySm = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 36.0, height: 1.1111, letterSpacing: -1.08, fontWeight: FontWeight.w800);
  static const TextStyle headline = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 28.0, height: 1.2143, letterSpacing: -0.7, fontWeight: FontWeight.w700);
  static const TextStyle titleLg = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 22.0, height: 1.2727, letterSpacing: -0.44, fontWeight: FontWeight.w600);
  static const TextStyle title = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 18.0, height: 1.3333, letterSpacing: -0.27, fontWeight: FontWeight.w600);
  static const TextStyle bodyLg = TextStyle(fontFamily: textFamily, fontFamilyFallback: textFallback, fontSize: 18.0, height: 1.5556, letterSpacing: 0.0, fontWeight: FontWeight.w400);
  static const TextStyle body = TextStyle(fontFamily: textFamily, fontFamilyFallback: textFallback, fontSize: 16.0, height: 1.5, letterSpacing: 0.0, fontWeight: FontWeight.w400);
  static const TextStyle bodySm = TextStyle(fontFamily: textFamily, fontFamilyFallback: textFallback, fontSize: 14.0, height: 1.4286, letterSpacing: 0.0, fontWeight: FontWeight.w400);
  static const TextStyle label = TextStyle(fontFamily: textFamily, fontFamilyFallback: textFallback, fontSize: 13.0, height: 1.2308, letterSpacing: 0.065, fontWeight: FontWeight.w500);
  static const TextStyle caption = TextStyle(fontFamily: textFamily, fontFamilyFallback: textFallback, fontSize: 12.0, height: 1.3333, letterSpacing: 0.0, fontWeight: FontWeight.w400);
  static const TextStyle overline = TextStyle(fontFamily: monoFamily, fontFamilyFallback: monoFallback, fontSize: 11.0, height: 1.4545, letterSpacing: 1.76, fontWeight: FontWeight.w500);
  static const TextStyle data = TextStyle(fontFamily: monoFamily, fontFamilyFallback: monoFallback, fontSize: 13.0, height: 1.5385, letterSpacing: 0.0, fontWeight: FontWeight.w500, fontFeatures: [FontFeature.tabularFigures()]);
  static const TextStyle numeralXl = TextStyle(fontFamily: displayFamily, fontFamilyFallback: displayFallback, fontSize: 64.0, height: 1.0, letterSpacing: -2.56, fontWeight: FontWeight.w800, fontFeatures: [FontFeature.tabularFigures()]);
}

/// 4 px base, 8 px rhythm. Even steps for layout; 1 and 3 only inside components.
abstract final class AdvisuSpace {
  static const double s0 = 0.0;
  static const double s0Half = 2.0;
  static const double s1 = 4.0;
  static const double s1Half = 6.0;
  static const double s2 = 8.0;
  static const double s3 = 12.0;
  static const double s4 = 16.0;
  static const double s5 = 20.0;
  static const double s6 = 24.0;
  static const double s8 = 32.0;
  static const double s10 = 40.0;
  static const double s12 = 48.0;
  static const double s16 = 64.0;
  static const double s20 = 80.0;
  static const double s24 = 96.0;
  static const double s32 = 128.0;
}

abstract final class AdvisuRadius {
  static const double none = 0.0;
  static const double xs = 6.0;
  static const double sm = 8.0;
  static const double md = 10.0;
  static const double control = 12.0;
  static const double card = 20.0;
  static const double sheet = 28.0;
  static const double hero = 36.0;
  static const double full = 9999.0;
}

abstract final class AdvisuBorder {
  static const double hairline = 1.0;
  static const double strong = 1.5;
  static const double focus = 2.0;
  static const double focusOffset = 2.0;
}

/// Elevation shadows per theme.
@immutable
class AdvisuShadows {
  const AdvisuShadows({
    required this.xs,
    required this.sm,
    required this.md,
    required this.lg,
    required this.primary,
  });
  final List<BoxShadow> xs;
  final List<BoxShadow> sm;
  final List<BoxShadow> md;
  final List<BoxShadow> lg;
  final List<BoxShadow> primary;

  static const light = AdvisuShadows(
    xs: [
      BoxShadow(color: Color(0x0F081A33), offset: Offset(0.0, 1.0), blurRadius: 2.0, spreadRadius: 0.0),
    ],
    sm: [
      BoxShadow(color: Color(0x0D081A33), offset: Offset(0.0, 1.0), blurRadius: 2.0, spreadRadius: 0.0),
      BoxShadow(color: Color(0x1A081A33), offset: Offset(0.0, 4.0), blurRadius: 12.0, spreadRadius: -4.0),
    ],
    md: [
      BoxShadow(color: Color(0x10081A33), offset: Offset(0.0, 2.0), blurRadius: 4.0, spreadRadius: -2.0),
      BoxShadow(color: Color(0x2E081A33), offset: Offset(0.0, 16.0), blurRadius: 32.0, spreadRadius: -16.0),
    ],
    lg: [
      BoxShadow(color: Color(0x14081A33), offset: Offset(0.0, 4.0), blurRadius: 8.0, spreadRadius: -4.0),
      BoxShadow(color: Color(0x47081A33), offset: Offset(0.0, 32.0), blurRadius: 64.0, spreadRadius: -24.0),
    ],
    primary: [
      BoxShadow(color: Color(0x8C004B93), offset: Offset(0.0, 10.0), blurRadius: 28.0, spreadRadius: -12.0),
    ],
  );

  static const dark = AdvisuShadows(
    xs: [
      BoxShadow(color: Color(0x66000000), offset: Offset(0.0, 1.0), blurRadius: 2.0, spreadRadius: 0.0),
    ],
    sm: [
      BoxShadow(color: Color(0x59000000), offset: Offset(0.0, 1.0), blurRadius: 2.0, spreadRadius: 0.0),
      BoxShadow(color: Color(0x66000000), offset: Offset(0.0, 4.0), blurRadius: 12.0, spreadRadius: -4.0),
    ],
    md: [
      BoxShadow(color: Color(0x59000000), offset: Offset(0.0, 2.0), blurRadius: 4.0, spreadRadius: -2.0),
      BoxShadow(color: Color(0xA6000000), offset: Offset(0.0, 16.0), blurRadius: 32.0, spreadRadius: -16.0),
    ],
    lg: [
      BoxShadow(color: Color(0x66000000), offset: Offset(0.0, 4.0), blurRadius: 8.0, spreadRadius: -4.0),
      BoxShadow(color: Color(0xCC000000), offset: Offset(0.0, 32.0), blurRadius: 64.0, spreadRadius: -24.0),
    ],
    primary: [
      BoxShadow(color: Color(0x991466D6), offset: Offset(0.0, 10.0), blurRadius: 28.0, spreadRadius: -12.0),
    ],
  );
}

/// Motion tokens. Under prefers-reduced-motion (Flutter: MediaQuery.disableAnimations) every duration becomes 0 except opacity fades, which drop to `fast`; ambient and scroll-linked motion stop.
abstract final class AdvisuMotion {
  static const Duration instant = Duration(milliseconds: 90);
  static const Duration fast = Duration(milliseconds: 150);
  static const Duration base = Duration(milliseconds: 220);
  static const Duration moderate = Duration(milliseconds: 320);
  static const Duration slow = Duration(milliseconds: 480);
  static const Duration deliberate = Duration(milliseconds: 720);
  static const Duration ambient = Duration(milliseconds: 1800);
  static const Cubic standard = Cubic(0.2, 0.0, 0.0, 1.0);
  static const Cubic decelerate = Cubic(0.0, 0.0, 0.2, 1.0);
  static const Cubic accelerate = Cubic(0.4, 0.0, 1.0, 1.0);
  static const Cubic spring = Cubic(0.34, 1.56, 0.64, 1.0);
  static const Cubic linear = Cubic(0.0, 0.0, 1.0, 1.0);
}

/// Layout metrics: breakpoints, containers, grid and chrome sizes.
abstract final class AdvisuLayout {
  static const double breakpointSm = 640.0;
  static const double breakpointMd = 768.0;
  static const double breakpointLg = 1024.0;
  static const double breakpointXl = 1280.0;
  static const double breakpointX2xl = 1536.0;
  static const double containerProse = 680.0;
  static const double containerPage = 1120.0;
  static const double containerWide = 1280.0;
  static const double phoneColumns = 4.0;
  static const double phoneGutter = 16.0;
  static const double phoneMargin = 16.0;
  static const double tabletColumns = 8.0;
  static const double tabletGutter = 20.0;
  static const double tabletMargin = 24.0;
  static const double desktopColumns = 12.0;
  static const double desktopGutter = 24.0;
  static const double desktopMargin = 32.0;
  static const double rail = 88.0;
  static const double titleBar = 64.0;
  static const double tabBar = 64.0;
  static const double touchTarget = 44.0;
}

abstract final class AdvisuIconMetrics {
  static const double grid = 24.0;
  static const double liveArea = 20.0;
  static const double stroke = 1.75;
  static const double cornerRadius = 2.5;
  static const double sizeSm = 16.0;
  static const double sizeMd = 20.0;
  static const double sizeLg = 24.0;
}

import 'package:flutter/material.dart';

import 'tokens.dart';

/// Brand values that Material's [ColorScheme] has no slot for (subtle/emphasis pairs, shell,
/// mark colours, shadows). Read with `context.advisu`.
@immutable
class AdvisuTheme extends ThemeExtension<AdvisuTheme> {
  const AdvisuTheme({required this.colors, required this.shadows, required this.dark});

  final AdvisuColors colors;
  final AdvisuShadows shadows;
  final bool dark;

  static const light = AdvisuTheme(
    colors: AdvisuColors.light,
    shadows: AdvisuShadows.light,
    dark: false,
  );
  static const darkTheme = AdvisuTheme(
    colors: AdvisuColors.dark,
    shadows: AdvisuShadows.dark,
    dark: true,
  );

  /// The two-stop blue of the mark's left leaf, also used for progress fills so the brand
  /// gradient means "progress toward graduation" everywhere it appears.
  LinearGradient get progressGradient => LinearGradient(
    colors: dark
        ? const [AdvisuPalette.blue400, AdvisuPalette.blue300]
        : const [AdvisuPalette.blue700, AdvisuPalette.blue500],
  );

  @override
  AdvisuTheme copyWith({AdvisuColors? colors, AdvisuShadows? shadows, bool? dark}) =>
      AdvisuTheme(
        colors: colors ?? this.colors,
        shadows: shadows ?? this.shadows,
        dark: dark ?? this.dark,
      );

  @override
  AdvisuTheme lerp(covariant AdvisuTheme? other, double t) {
    if (other == null) return this;
    return AdvisuTheme(
      colors: AdvisuColors.lerp(colors, other.colors, t),
      shadows: t < 0.5 ? shadows : other.shadows,
      dark: t < 0.5 ? dark : other.dark,
    );
  }
}

extension AdvisuContext on BuildContext {
  AdvisuTheme get advisu => Theme.of(this).extension<AdvisuTheme>()!;
  AdvisuColors get colors => advisu.colors;
}

/// The active-tab marker: a short amber tick centred on the top edge of the indicator box
/// (above the icon) instead of Material's filled pill.
class TabTickBorder extends ShapeBorder {
  const TabTickBorder({this.width = 20, this.thickness = 3});
  final double width;
  final double thickness;

  Rect _tick(Rect rect) => Rect.fromLTWH(rect.center.dx - width / 2, rect.top - AdvisuSpace.s1, width, thickness);

  @override
  EdgeInsetsGeometry get dimensions => EdgeInsets.zero;

  @override
  Path getInnerPath(Rect rect, {TextDirection? textDirection}) => getOuterPath(rect);

  @override
  Path getOuterPath(Rect rect, {TextDirection? textDirection}) =>
      Path()..addRRect(RRect.fromRectAndRadius(_tick(rect), Radius.circular(thickness / 2)));

  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {}

  @override
  ShapeBorder scale(double t) => TabTickBorder(width: width * t, thickness: thickness * t);
}

/// Material requires 48 dp; the shared token (44) is the iOS/web minimum. The larger wins.
const double minTapTarget = kMinInteractiveDimension;

ThemeData buildTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final c = dark ? AdvisuColors.dark : AdvisuColors.light;
  final extension = dark ? AdvisuTheme.darkTheme : AdvisuTheme.light;

  final scheme = ColorScheme(
    brightness: brightness,
    primary: c.primary,
    onPrimary: c.onPrimary,
    primaryContainer: c.primarySubtle,
    onPrimaryContainer: c.primaryEmphasis,
    secondary: c.secondary,
    onSecondary: c.onSecondary,
    secondaryContainer: c.secondarySubtle,
    onSecondaryContainer: c.secondaryEmphasis,
    tertiary: c.accent,
    onTertiary: c.onAccent,
    tertiaryContainer: c.accentSubtle,
    onTertiaryContainer: c.accentEmphasis,
    error: c.danger,
    onError: c.onDanger,
    errorContainer: dark ? AdvisuPalette.red700.withValues(alpha: 0.24) : AdvisuPalette.red100,
    onErrorContainer: c.dangerEmphasis,
    surface: c.surface,
    onSurface: c.foreground,
    onSurfaceVariant: c.foregroundMuted,
    surfaceContainerLowest: c.background,
    surfaceContainerLow: c.surface,
    surfaceContainer: c.surface,
    surfaceContainerHigh: c.surfaceRaised,
    surfaceContainerHighest: c.surfaceSunken,
    outline: c.borderStrong,
    outlineVariant: c.border,
    shadow: AdvisuPalette.blue950,
    scrim: AdvisuPalette.blue950,
    inverseSurface: c.shell,
    onInverseSurface: c.onShell,
    inversePrimary: AdvisuPalette.blue300,
    surfaceTint: Colors.transparent,
  );

  TextStyle on(TextStyle style, Color color) => style.copyWith(color: color);
  final textTheme = TextTheme(
    displayLarge: on(AdvisuType.displayLg, c.foreground),
    displayMedium: on(AdvisuType.displayMd, c.foreground),
    displaySmall: on(AdvisuType.displaySm, c.foreground),
    headlineLarge: on(AdvisuType.displaySm, c.foreground),
    headlineMedium: on(AdvisuType.headline, c.foreground),
    headlineSmall: on(AdvisuType.titleLg, c.foreground),
    titleLarge: on(AdvisuType.titleLg, c.foreground),
    titleMedium: on(AdvisuType.title, c.foreground),
    titleSmall: on(AdvisuType.bodySm.copyWith(fontWeight: FontWeight.w600), c.foreground),
    bodyLarge: on(AdvisuType.body, c.foreground),
    bodyMedium: on(AdvisuType.bodySm, c.foreground),
    bodySmall: on(AdvisuType.caption, c.foregroundMuted),
    labelLarge: on(AdvisuType.bodySm.copyWith(fontWeight: FontWeight.w600, height: 1.25), c.foreground),
    labelMedium: on(AdvisuType.label, c.foreground),
    labelSmall: on(AdvisuType.overline, c.foregroundMuted),
  );

  final control = BorderRadius.circular(AdvisuRadius.control);
  final card = BorderRadius.circular(AdvisuRadius.card);
  final buttonText = AdvisuType.body.copyWith(fontWeight: FontWeight.w600, height: 1.25);
  const buttonPadding = EdgeInsets.symmetric(horizontal: AdvisuSpace.s5, vertical: AdvisuSpace.s3);

  OutlineInputBorder inputBorder(Color color, [double width = AdvisuBorder.hairline]) =>
      OutlineInputBorder(borderRadius: control, borderSide: BorderSide(color: color, width: width));

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: scheme,
    textTheme: textTheme,
    scaffoldBackgroundColor: c.background,
    canvasColor: c.background,
    splashFactory: InkRipple.splashFactory,
    materialTapTargetSize: MaterialTapTargetSize.padded,
    visualDensity: VisualDensity.standard,
    extensions: [extension],
    iconTheme: IconThemeData(color: c.foreground, size: AdvisuIconMetrics.sizeLg),
    appBarTheme: AppBarTheme(
      backgroundColor: c.background,
      foregroundColor: c.foreground,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      // docs/design_system.md §4: phone title bar 56 (the 64 token is the desktop bar).
      toolbarHeight: kToolbarHeight,
      titleSpacing: AdvisuSpace.s4,
      titleTextStyle: on(AdvisuType.title, c.foreground),
    ),
    cardTheme: CardThemeData(
      color: c.surface,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: card, side: BorderSide(color: c.border)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: c.primary,
        foregroundColor: c.onPrimary,
        disabledBackgroundColor: c.surfaceSunken,
        disabledForegroundColor: c.foregroundMuted,
        minimumSize: const Size(minTapTarget, 52),
        padding: buttonPadding,
        shape: RoundedRectangleBorder(borderRadius: control),
        textStyle: buttonText,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: c.foreground,
        minimumSize: const Size(minTapTarget, minTapTarget),
        padding: buttonPadding,
        shape: RoundedRectangleBorder(borderRadius: control),
        side: BorderSide(color: c.borderStrong),
        textStyle: buttonText.copyWith(fontSize: AdvisuType.bodySm.fontSize),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: c.primaryEmphasis,
        minimumSize: const Size(minTapTarget, minTapTarget),
        padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3),
        shape: RoundedRectangleBorder(borderRadius: control),
        textStyle: buttonText.copyWith(fontSize: AdvisuType.bodySm.fontSize),
      ),
    ),
    iconButtonTheme: IconButtonThemeData(
      style: IconButton.styleFrom(
        foregroundColor: c.foreground,
        minimumSize: const Size.square(minTapTarget),
        shape: RoundedRectangleBorder(borderRadius: control),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: dark ? c.background : c.surface,
      hintStyle: on(AdvisuType.body, c.foregroundMuted),
      labelStyle: on(AdvisuType.body, c.foregroundMuted),
      floatingLabelStyle: on(AdvisuType.label, c.primaryEmphasis),
      prefixIconColor: c.foregroundMuted,
      suffixIconColor: c.foregroundMuted,
      // 24-px line + 2 × 12 = 48-px inputs (design system §8: 44–48).
      contentPadding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s4, vertical: AdvisuSpace.s3),
      border: inputBorder(c.borderStrong),
      enabledBorder: inputBorder(c.borderStrong),
      focusedBorder: inputBorder(c.ring, AdvisuBorder.focus),
      errorBorder: inputBorder(c.dangerEmphasis),
      focusedErrorBorder: inputBorder(c.dangerEmphasis, AdvisuBorder.focus),
      errorStyle: on(AdvisuType.caption, c.dangerEmphasis),
    ),
    // "Night frames, day works": the phone tab bar is a navy frame; amber marks the active tab
    // with a tick above its icon (design system §1, principles 2 and 3).
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: c.shell,
      surfaceTintColor: Colors.transparent,
      shadowColor: Colors.transparent,
      elevation: 0,
      height: AdvisuLayout.tabBar + AdvisuSpace.s2,
      indicatorColor: c.accent,
      indicatorShape: const TabTickBorder(),
      overlayColor: WidgetStatePropertyAll(c.onShell.withValues(alpha: 0.08)),
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      labelTextStyle: WidgetStateProperty.resolveWith(
        (states) => AdvisuType.label.copyWith(
          fontSize: AdvisuType.caption.fontSize,
          fontWeight: states.contains(WidgetState.selected) ? FontWeight.w700 : FontWeight.w500,
          color: states.contains(WidgetState.selected) ? c.onShell : c.onShellMuted,
        ),
      ),
      iconTheme: WidgetStateProperty.resolveWith(
        (states) => IconThemeData(
          size: AdvisuIconMetrics.sizeLg,
          color: states.contains(WidgetState.selected) ? c.onShell : c.onShellMuted,
        ),
      ),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        minimumSize: const WidgetStatePropertyAll(Size(0, minTapTarget)),
        shape: WidgetStatePropertyAll(RoundedRectangleBorder(borderRadius: control)),
        side: WidgetStatePropertyAll(BorderSide(color: c.borderStrong)),
        textStyle: WidgetStatePropertyAll(on(AdvisuType.bodySm, c.foreground).copyWith(fontWeight: FontWeight.w600)),
        backgroundColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? c.primarySubtle : Colors.transparent,
        ),
        foregroundColor: WidgetStateProperty.resolveWith(
          (states) => states.contains(WidgetState.selected) ? c.primaryEmphasis : c.foreground,
        ),
      ),
    ),
    chipTheme: ChipThemeData(
      backgroundColor: c.surfaceSunken,
      side: BorderSide(color: c.border),
      labelStyle: on(AdvisuType.label, c.foreground),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(AdvisuRadius.sm)),
    ),
    listTileTheme: ListTileThemeData(
      minVerticalPadding: AdvisuSpace.s2,
      minTileHeight: minTapTarget + AdvisuSpace.s2,
      iconColor: c.foregroundMuted,
      titleTextStyle: on(AdvisuType.body, c.foreground).copyWith(fontWeight: FontWeight.w600),
      subtitleTextStyle: on(AdvisuType.bodySm, c.foregroundMuted),
      shape: RoundedRectangleBorder(borderRadius: control),
    ),
    dividerTheme: DividerThemeData(color: c.border, thickness: AdvisuBorder.hairline, space: 1),
    progressIndicatorTheme: ProgressIndicatorThemeData(
      color: dark ? c.primaryEmphasis : c.primary,
      linearTrackColor: c.surfaceSunken,
      circularTrackColor: Colors.transparent,
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: c.shell,
      contentTextStyle: on(AdvisuType.bodySm, c.onShell),
      actionTextColor: AdvisuPalette.amber300,
      shape: RoundedRectangleBorder(borderRadius: control),
    ),
    tooltipTheme: TooltipThemeData(
      decoration: BoxDecoration(color: c.shell, borderRadius: BorderRadius.circular(AdvisuRadius.sm)),
      textStyle: on(AdvisuType.caption, c.onShell),
      padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3, vertical: AdvisuSpace.s2),
      waitDuration: AdvisuMotion.slow,
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: c.surface,
      surfaceTintColor: Colors.transparent,
      dragHandleColor: c.borderStrong,
      showDragHandle: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(AdvisuRadius.sheet)),
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: c.surfaceRaised,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(AdvisuRadius.sheet)),
      titleTextStyle: on(AdvisuType.titleLg, c.foreground),
      contentTextStyle: on(AdvisuType.body, c.foreground),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: c.surfaceRaised,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: control),
    ),
    dropdownMenuTheme: DropdownMenuThemeData(
      textStyle: on(AdvisuType.body, c.foreground),
      menuStyle: MenuStyle(
        backgroundColor: WidgetStatePropertyAll(c.surfaceRaised),
        surfaceTintColor: const WidgetStatePropertyAll(Colors.transparent),
        shape: WidgetStatePropertyAll(RoundedRectangleBorder(borderRadius: control)),
      ),
    ),
    textSelectionTheme: TextSelectionThemeData(
      cursorColor: c.ring,
      selectionColor: c.ring.withValues(alpha: 0.28),
      selectionHandleColor: c.ring,
    ),
  );
}

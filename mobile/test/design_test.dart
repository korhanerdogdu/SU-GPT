import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:advisu_mobile/design/icons.dart';
import 'package:advisu_mobile/design/svg_path.dart';
import 'package:advisu_mobile/design/theme.dart';
import 'package:advisu_mobile/design/tokens.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../tool/gen_tokens.dart';

/// WCAG 2.x relative luminance and contrast ratio.
double _luminance(Color color) {
  double channel(double c) => c <= 0.03928 ? c / 12.92 : math.pow((c + 0.055) / 1.055, 2.4).toDouble();
  return 0.2126 * channel(color.r) + 0.7152 * channel(color.g) + 0.0722 * channel(color.b);
}

double contrast(Color a, Color b) {
  final la = _luminance(a);
  final lb = _luminance(b);
  return (math.max(la, lb) + 0.05) / (math.min(la, lb) + 0.05);
}

Rect _tightBounds(Path path) {
  var bounds = Rect.zero;
  var first = true;
  for (final metric in path.computeMetrics()) {
    for (double d = 0; d <= metric.length; d += 0.1) {
      final point = metric.getTangentForOffset(d)!.position;
      final dot = Rect.fromCircle(center: point, radius: 0);
      bounds = first ? dot : bounds.expandToInclude(dot);
      first = false;
    }
  }
  return bounds;
}

void main() {
  group('token pipeline', () {
    final source = File('../frontend/src/design/tokens.json');

    test('lib/design/tokens.dart is regenerated from tokens.json (not hand-edited)', () {
      if (!source.existsSync()) {
        markTestSkipped('frontend/src/design/tokens.json is not available next to mobile/');
        return;
      }
      final json = jsonDecode(source.readAsStringSync()) as Map<String, dynamic>;
      final generated = generateTokens(json);
      expect(
        File('lib/design/tokens.dart').readAsStringSync(),
        generated,
        reason: 'Run `dart run tool/gen_tokens.dart` from mobile/ after changing tokens.json.',
      );
      expect(tokensVersion, json['version']);
    });

    test('generated values match the source for representative tokens', () {
      expect(AdvisuPalette.blue700, const Color(0xFF004B93));
      expect(AdvisuColors.light.primary, const Color(0xFF004B93));
      expect(AdvisuColors.dark.primary, const Color(0xFF1466D6));
      expect(AdvisuColors.light.accent, const Color(0xFFF6A823));
      expect(AdvisuColors.light.secondary, const Color(0xFF1F948C));
      // #RRGGBBAA in JSON becomes 0xAARRGGBB in Dart.
      expect(AdvisuShadows.light.xs.single.color, const Color(0x0F081A33));
      expect(AdvisuSpace.s0Half, 2);
      expect(AdvisuSpace.s4, 16);
      expect(AdvisuRadius.card, 20);
      expect(AdvisuMotion.base, const Duration(milliseconds: 220));
      expect(AdvisuMotion.spring, const Cubic(0.34, 1.56, 0.64, 1));
      expect(AdvisuType.body.fontSize, 16);
      expect(AdvisuType.body.height, 1.5);
      expect(AdvisuType.displaySm.letterSpacing, closeTo(-1.08, 1e-9));
      expect(AdvisuCategorical.values, hasLength(6));
    });

    test('every spacing token sits on the 4-pt grid (2 and 6 only inside components)', () {
      const steps = [
        AdvisuSpace.s1, AdvisuSpace.s2, AdvisuSpace.s3, AdvisuSpace.s4, AdvisuSpace.s5,
        AdvisuSpace.s6, AdvisuSpace.s8, AdvisuSpace.s10, AdvisuSpace.s12, AdvisuSpace.s16,
      ];
      for (final step in steps) {
        expect(step % 4, 0, reason: '$step');
      }
    });
  });

  group('contrast (WCAG AA)', () {
    // Text pairs the app actually renders. 4.5:1 for normal text.
    final pairs = <String, (Color Function(AdvisuColors), Color Function(AdvisuColors))>{
      'foreground / background': ((c) => c.foreground, (c) => c.background),
      'foreground / surface': ((c) => c.foreground, (c) => c.surface),
      'foreground-muted / background': ((c) => c.foregroundMuted, (c) => c.background),
      'foreground-muted / surface': ((c) => c.foregroundMuted, (c) => c.surface),
      'foreground-muted / surface-sunken': ((c) => c.foregroundMuted, (c) => c.surfaceSunken),
      'on-primary / primary': ((c) => c.onPrimary, (c) => c.primary),
      'primary-emphasis / background': ((c) => c.primaryEmphasis, (c) => c.background),
      'primary-emphasis / surface': ((c) => c.primaryEmphasis, (c) => c.surface),
      'primary-emphasis / primary-subtle': ((c) => c.primaryEmphasis, (c) => c.primarySubtle),
      'secondary-emphasis / secondary-subtle': ((c) => c.secondaryEmphasis, (c) => c.secondarySubtle),
      'accent-emphasis / accent-subtle': ((c) => c.accentEmphasis, (c) => c.accentSubtle),
      'danger-emphasis / surface': ((c) => c.dangerEmphasis, (c) => c.surface),
      'on-shell / shell': ((c) => c.onShell, (c) => c.shell),
      'on-danger / danger': ((c) => c.onDanger, (c) => c.danger),
    };

    for (final (name, colors) in [('light', AdvisuColors.light), ('dark', AdvisuColors.dark)]) {
      for (final entry in pairs.entries) {
        test('$name ${entry.key} >= 4.5', () {
          final ratio = contrast(entry.value.$1(colors), entry.value.$2(colors));
          expect(ratio, greaterThanOrEqualTo(4.5), reason: ratio.toStringAsFixed(2));
        });
      }
    }

    test('white passes on every categorical schedule fill', () {
      for (final fill in [...AdvisuCategorical.values, AdvisuCategorical.conflict]) {
        expect(contrast(AdvisuCategorical.onFill, fill), greaterThanOrEqualTo(4.5));
      }
    });

    test('graphics-only colours clear the 3:1 non-text minimum', () {
      expect(contrast(AdvisuColors.light.secondary, AdvisuColors.light.surface), greaterThanOrEqualTo(3));
      expect(contrast(AdvisuColors.dark.primary, AdvisuColors.dark.surface), greaterThanOrEqualTo(3));
      expect(contrast(AdvisuColors.light.ring, AdvisuColors.light.surface), greaterThanOrEqualTo(3));
      expect(contrast(AdvisuColors.dark.ring, AdvisuColors.dark.surface), greaterThanOrEqualTo(3));
    });
  });

  group('theme', () {
    test('light and dark themes are built from the tokens', () {
      for (final brightness in Brightness.values) {
        final theme = buildTheme(brightness);
        final colors = brightness == Brightness.dark ? AdvisuColors.dark : AdvisuColors.light;
        expect(theme.colorScheme.brightness, brightness);
        expect(theme.colorScheme.primary, colors.primary);
        expect(theme.scaffoldBackgroundColor, colors.background);
        expect(theme.extension<AdvisuTheme>()!.colors.primaryEmphasis, colors.primaryEmphasis);
        expect(theme.textTheme.bodyLarge!.fontSize, AdvisuType.body.fontSize);
        expect(theme.textTheme.headlineMedium!.fontSize, AdvisuType.headline.fontSize);
        // Text buttons use the emphasis colour so links pass AA in dark mode too.
        final textButton = theme.textButtonTheme.style!.foregroundColor!.resolve({});
        expect(textButton, colors.primaryEmphasis);
        // Every button reaches the 48-dp Material tap target.
        expect(theme.outlinedButtonTheme.style!.minimumSize!.resolve({})!.height, greaterThanOrEqualTo(48));
        expect(theme.textButtonTheme.style!.minimumSize!.resolve({})!.height, greaterThanOrEqualTo(48));
        expect(theme.iconButtonTheme.style!.minimumSize!.resolve({})!.height, greaterThanOrEqualTo(48));
      }
    });

    test('the extension interpolates between themes', () {
      final mid = AdvisuTheme.light.lerp(AdvisuTheme.darkTheme, 0.5);
      expect(mid.colors.background, Color.lerp(AdvisuColors.light.background, AdvisuColors.dark.background, 0.5));
    });
  });

  group('svg path parser', () {
    test('absolute, relative, smooth and arc commands produce the expected bounds', () {
      expect(parseSvgPath('M2 2H22V22H2Z').getBounds(), const Rect.fromLTRB(2, 2, 22, 22));
      expect(parseSvgPath('m2 2h20v20h-20z').getBounds(), const Rect.fromLTRB(2, 2, 22, 22));
      final arc = parseSvgPath('M4 12a8 8 0 0 1 16 0').getBounds();
      expect(arc.left, closeTo(4, 0.01));
      expect(arc.right, closeTo(20, 0.01));
      expect(arc.top, closeTo(4, 0.01));
      // Compact numbers: ".55.1" is 0.55 then 0.1; "-2.5-2.5" is two numbers.
      final compact = parseSvgPath('M0 0l.55.1l-2.5-2.5').getBounds();
      expect(compact.left, closeTo(-1.95, 1e-6));
      expect(compact.top, closeTo(-2.4, 1e-6));
      expect(() => parseSvgPath('X1 2'), throwsFormatException);
    });

    test('every icon parses and stays inside the 24-unit grid', () {
      for (final icon in AdvisuIcons.all) {
        for (final shape in icon.shapes) {
          // Path.getBounds includes curve control points; sample the outline for tight bounds.
          final bounds = _tightBounds(shape.build());
          expect(bounds.left, greaterThanOrEqualTo(1.5), reason: icon.name);
          expect(bounds.top, greaterThanOrEqualTo(1.5), reason: icon.name);
          expect(bounds.right, lessThanOrEqualTo(22.5), reason: icon.name);
          expect(bounds.bottom, lessThanOrEqualTo(22.5), reason: icon.name);
        }
      }
    });
  });

  testWidgets('icon gallery renders every icon; decorative icons are hidden from semantics', (tester) async {
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildTheme(Brightness.light),
        home: Scaffold(
          body: Wrap(
            children: [
              for (final icon in AdvisuIcons.all) AdvisuIcon(icon),
              const AdvisuIcon(AdvisuIcons.search, semanticLabel: 'Search'),
            ],
          ),
        ),
      ),
    );
    expect(find.byType(AdvisuIcon), findsNWidgets(AdvisuIcons.all.length + 1));
    expect(find.bySemanticsLabel('Search'), findsOneWidget);
    expect(find.bySemanticsLabel('Chat'), findsNothing);
    handle.dispose();
  });
}

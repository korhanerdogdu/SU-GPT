import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../design/icons.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../l10n.dart';
import '../state.dart';

/// Horizontal page margin from the token grid (phone 16, tablet 24).
double pageMargin(BuildContext context) =>
    MediaQuery.sizeOf(context).width >= AdvisuLayout.breakpointMd ? AdvisuLayout.tabletMargin : AdvisuLayout.phoneMargin;

/// Centres page content and caps it at the prose container width on tablets.
class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children, this.controller, this.bottom = AdvisuSpace.s8});
  final List<Widget> children;
  final ScrollController? controller;
  final double bottom;

  @override
  Widget build(BuildContext context) {
    final margin = pageMargin(context);
    // Pages are short, so the whole column is built (no lazy list): every control is reachable
    // by accessibility services and by `ensureVisible` in tests.
    return SingleChildScrollView(
      controller: controller,
      padding: EdgeInsets.fromLTRB(margin, AdvisuSpace.s2, margin, bottom),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: AdvisuLayout.containerProse),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
        ),
      ),
    );
  }
}

/// Uppercase mono label (type token `overline`) above headlines, fields and sections.
class Eyebrow extends StatelessWidget {
  const Eyebrow(this.text, {super.key, this.color, this.textAlign, this.marker = false});
  final String text;
  final Color? color;
  final TextAlign? textAlign;

  /// Page-level eyebrows carry the amber 6-px square (design system §3); section labels don't.
  final bool marker;

  @override
  Widget build(BuildContext context) {
    final locale = AppScope.maybeOf(context)?.locale ?? 'en';
    final label = Text(
      upperFor(locale, text),
      textAlign: textAlign,
      style: AdvisuType.overline.copyWith(color: color ?? context.colors.foregroundMuted),
    );
    if (!marker) return label;
    return Row(
      children: [
        Container(width: 6, height: 6, color: context.colors.accent),
        const SizedBox(width: AdvisuSpace.s2),
        Flexible(child: label),
      ],
    );
  }
}

/// Page rhythm shared with the web: eyebrow → headline → one-sentence lede.
class PageIntro extends StatelessWidget {
  const PageIntro({super.key, required this.eyebrow, required this.title, this.lede, this.trailing});
  final String eyebrow;
  final String title;
  final String? lede;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final colors = context.colors;
    return Padding(
      padding: const EdgeInsets.only(top: AdvisuSpace.s2, bottom: AdvisuSpace.s6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Eyebrow(eyebrow, color: colors.primaryEmphasis, marker: true),
                const SizedBox(height: AdvisuSpace.s2),
                Semantics(
                  header: true,
                  child: Text(title, style: AdvisuType.headline.copyWith(color: colors.foreground)),
                ),
                if (lede != null) ...[
                  const SizedBox(height: AdvisuSpace.s2),
                  Text(lede!, style: AdvisuType.body.copyWith(color: colors.foregroundMuted)),
                ],
              ],
            ),
          ),
          ?trailing,
        ],
      ),
    );
  }
}

/// The base container: surface, hairline border, card radius, token shadow.
class SurfaceCard extends StatelessWidget {
  const SurfaceCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(AdvisuSpace.s5),
    this.color,
    this.borderColor,
    this.elevated = false,
  });
  final Widget child;
  final EdgeInsetsGeometry padding;
  final Color? color;
  final Color? borderColor;
  final bool elevated;

  @override
  Widget build(BuildContext context) {
    final advisu = context.advisu;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: color ?? advisu.colors.surface,
        borderRadius: BorderRadius.circular(AdvisuRadius.card),
        border: Border.all(color: borderColor ?? advisu.colors.border),
        boxShadow: elevated ? advisu.shadows.md : advisu.shadows.xs,
      ),
      child: Padding(padding: padding, child: child),
    );
  }
}

enum Tone { neutral, primary, success, accent, danger }

({Color bg, Color fg}) toneColors(BuildContext context, Tone tone) {
  final c = context.colors;
  return switch (tone) {
    Tone.neutral => (bg: c.surfaceSunken, fg: c.foregroundMuted),
    Tone.primary => (bg: c.primarySubtle, fg: c.primaryEmphasis),
    Tone.success => (bg: c.secondarySubtle, fg: c.secondaryEmphasis),
    Tone.accent => (bg: c.accentSubtle, fg: c.accentEmphasis),
    Tone.danger => (bg: Theme.of(context).colorScheme.errorContainer, fg: c.dangerEmphasis),
  };
}

/// Small rounded status label. Colour is never the only signal: the text names the state.
class StatusChip extends StatelessWidget {
  const StatusChip({super.key, required this.label, this.tone = Tone.neutral, this.icon});
  final String label;
  final Tone tone;
  final AdvisuIconData? icon;

  @override
  Widget build(BuildContext context) {
    final colors = toneColors(context, tone);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s2 + 2, vertical: AdvisuSpace.s1),
      decoration: BoxDecoration(color: colors.bg, borderRadius: BorderRadius.circular(AdvisuRadius.full)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            AdvisuIcon(icon!, size: AdvisuIconMetrics.sizeSm, color: colors.fg),
            const SizedBox(width: AdvisuSpace.s1),
          ],
          Flexible(
            child: Text(
              label,
              style: AdvisuType.label.copyWith(color: colors.fg, fontWeight: FontWeight.w600),
              overflow: TextOverflow.ellipsis,
            ),
          ),
        ],
      ),
    );
  }
}

/// Square icon tile: a subtle tinted background with the icon in the emphasis colour.
class IconTile extends StatelessWidget {
  const IconTile(this.icon, {super.key, this.tone = Tone.primary, this.size = 40});
  final AdvisuIconData icon;
  final Tone tone;
  final double size;

  @override
  Widget build(BuildContext context) {
    final colors = toneColors(context, tone);
    return Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: colors.bg, borderRadius: BorderRadius.circular(AdvisuRadius.control)),
      child: AdvisuIcon(icon, size: size >= 48 ? AdvisuIconMetrics.sizeLg : AdvisuIconMetrics.sizeMd, color: colors.fg),
    );
  }
}

/// Progress toward a requirement, filled with the brand progress gradient. Animates on change
/// with the `slow`/`decelerate` tokens (instant under reduced motion).
class BrandProgress extends StatelessWidget {
  const BrandProgress({super.key, required this.value, this.height = 8, this.complete = false, this.semanticLabel});
  final double value;
  final double height;
  final bool complete;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final advisu = context.advisu;
    final clamped = value.clamp(0.0, 1.0);
    final bar = ClipRRect(
      borderRadius: BorderRadius.circular(height),
      child: Container(
        height: height,
        color: advisu.colors.surfaceSunken,
        alignment: Alignment.centerLeft,
        child: TweenAnimationBuilder<double>(
          tween: Tween(end: clamped),
          duration: Motion.of(context).slow,
          curve: AdvisuMotion.decelerate,
          builder: (context, fill, _) => FractionallySizedBox(
            widthFactor: fill,
            child: DecoratedBox(
              decoration: BoxDecoration(
                gradient: complete
                    ? LinearGradient(colors: [advisu.colors.secondary, advisu.colors.secondary])
                    : advisu.progressGradient,
                borderRadius: BorderRadius.circular(height),
              ),
              child: const SizedBox.expand(),
            ),
          ),
        ),
      ),
    );
    return Semantics(
      label: semanticLabel,
      value: '${(clamped * 100).round()}%',
      child: ExcludeSemantics(child: bar),
    );
  }
}

/// Generated illustrations are flat art on white; on any other surface they sit in a white
/// "print frame" (as on the web) so the edge reads as deliberate in both themes.
class PrintFrame extends StatelessWidget {
  const PrintFrame({
    super.key,
    required this.asset,
    required this.aspectRatio,
    this.maxHeight,
    this.padding = AdvisuSpace.s3,
    this.zoom = 1,
  });
  final String asset;
  final double aspectRatio;
  final double? maxHeight;
  final double padding;

  /// Crops into the art's own white margin (spot illustrations are drawn with generous space).
  final double zoom;

  @override
  Widget build(BuildContext context) {
    final advisu = context.advisu;
    Widget image = AspectRatio(
      aspectRatio: aspectRatio,
      child: Transform.scale(
        scale: zoom,
        child: Image.asset(
          asset,
          fit: BoxFit.contain,
          excludeFromSemantics: true,
          filterQuality: FilterQuality.medium,
          errorBuilder: (context, error, stack) => const SizedBox.shrink(),
        ),
      ),
    );
    if (maxHeight != null) {
      image = ConstrainedBox(constraints: BoxConstraints(maxHeight: maxHeight!), child: image);
    }
    if (advisu.dark) {
      // Dark mode: the print sits on a blue-100 frame and is dimmed to 86 % (design system §9).
      image = ColorFiltered(
        colorFilter: const ColorFilter.matrix([
          0.86, 0, 0, 0, 0, //
          0, 0.86, 0, 0, 0, //
          0, 0, 0.86, 0, 0, //
          0, 0, 0, 1, 0, //
        ]),
        child: image,
      );
    }
    // Illustration frames use the hero radius; the inner clip shrinks by the padding.
    final outer = maxHeight != null && maxHeight! < 200 ? AdvisuRadius.card : AdvisuRadius.hero;
    return ExcludeSemantics(
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: advisu.dark ? AdvisuPalette.blue100 : AdvisuPalette.ink0,
          borderRadius: BorderRadius.circular(outer),
          border: Border.all(color: advisu.dark ? AdvisuPalette.blue200 : advisu.colors.border),
          boxShadow: advisu.shadows.sm,
        ),
        child: Padding(
          padding: EdgeInsets.all(padding),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(math.max(AdvisuRadius.sm, outer - padding)),
            child: image,
          ),
        ),
      ),
    );
  }
}

/// Centred empty state: icon tile, title, body and an optional action.
class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.title, required this.body, this.action});
  final AdvisuIconData icon;
  final String title;
  final String body;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final colors = context.colors;
    return SurfaceCard(
      padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s6, vertical: AdvisuSpace.s8),
      child: Column(
        children: [
          IconTile(icon, size: 56),
          const SizedBox(height: AdvisuSpace.s4),
          Text(title, textAlign: TextAlign.center, style: AdvisuType.title.copyWith(color: colors.foreground)),
          const SizedBox(height: AdvisuSpace.s2),
          Text(body, textAlign: TextAlign.center, style: AdvisuType.bodySm.copyWith(color: colors.foregroundMuted)),
          if (action != null) ...[const SizedBox(height: AdvisuSpace.s5), action!],
        ],
      ),
    );
  }
}

/// A big tabular numeral with a unit, for stats that come from the server.
class Stat extends StatelessWidget {
  const Stat({super.key, required this.value, required this.label, this.valueKey});
  final String value;
  final String label;
  final Key? valueKey;

  @override
  Widget build(BuildContext context) {
    final colors = context.colors;
    return Semantics(
      container: true,
      label: '$label: $value',
      excludeSemantics: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            value,
            key: valueKey,
            style: AdvisuType.headline.copyWith(
              color: colors.foreground,
              fontFeatures: const [FontFeature.tabularFigures()],
            ),
          ),
          const SizedBox(height: AdvisuSpace.s1),
          Text(label, style: AdvisuType.caption.copyWith(color: colors.foregroundMuted)),
        ],
      ),
    );
  }
}

/// Inline error / notice line with an icon, announced politely to screen readers.
class InlineNotice extends StatelessWidget {
  const InlineNotice(this.text, {super.key, this.tone = Tone.danger, this.textKey});
  final String text;
  final Tone tone;
  final Key? textKey;

  @override
  Widget build(BuildContext context) {
    final colors = toneColors(context, tone);
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3, vertical: AdvisuSpace.s2 + 2),
        decoration: BoxDecoration(color: colors.bg, borderRadius: BorderRadius.circular(AdvisuRadius.control)),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(top: 1),
              child: AdvisuIcon(tone == Tone.danger ? AdvisuIcons.alert : AdvisuIcons.info, size: AdvisuIconMetrics.sizeMd, color: colors.fg),
            ),
            const SizedBox(width: AdvisuSpace.s2),
            Expanded(
              child: Text(text, key: textKey, style: AdvisuType.bodySm.copyWith(color: colors.fg, fontWeight: FontWeight.w500)),
            ),
          ],
        ),
      ),
    );
  }
}

/// A 20-px spinner in the current foreground colour, for buttons.
class ButtonSpinner extends StatelessWidget {
  const ButtonSpinner({super.key, this.color});
  final Color? color;

  @override
  Widget build(BuildContext context) => SizedBox.square(
    dimension: AdvisuIconMetrics.sizeMd,
    child: CircularProgressIndicator(strokeWidth: 2, color: color ?? DefaultTextStyle.of(context).style.color),
  );
}

/// New content rises [distance] px (default 12) and fades in (`slow`, decelerate): chat turns,
/// onboarding turns, pipeline steps. Under reduced motion nothing moves and the fade drops to
/// `fast`.
class RiseIn extends StatelessWidget {
  const RiseIn({super.key, required this.child, this.distance = 12});
  final Widget child;
  final double distance;

  @override
  Widget build(BuildContext context) {
    final motion = Motion.of(context);
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: motion.fade(AdvisuMotion.slow),
      curve: AdvisuMotion.decelerate,
      child: child,
      builder: (context, t, child) => Opacity(
        opacity: t,
        alwaysIncludeSemantics: true,
        child: motion.reduced
            ? child
            : Transform.translate(
                offset: Offset(0, distance * (1 - t)),
                child: child,
              ),
      ),
    );
  }
}

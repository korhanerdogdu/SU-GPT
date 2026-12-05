import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../api.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';

enum UsageLevel { ok, warn, critical }

UsageLevel usageLevel(Usage usage) {
  if (usage.remaining <= 0) return UsageLevel.critical;
  final ratio = usage.limit <= 0 ? 0 : usage.remaining / usage.limit;
  return ratio <= 0.25 ? UsageLevel.warn : UsageLevel.ok;
}

/// Remaining daily questions as a count on a small ring (the web meter's design), so the student
/// sees what is left before running out. Exempt accounts see nothing: a meter that never moves is
/// noise. Tapping shows the full sentence; screen readers get it as the node's value.
class UsageMeter extends StatelessWidget {
  const UsageMeter({super.key, required this.usage});
  final Usage? usage;

  @override
  Widget build(BuildContext context) {
    final usage = this.usage;
    if (usage == null || usage.exempt) return const SizedBox.shrink();
    final app = AppScope.of(context);
    final c = context.colors;
    final level = usageLevel(usage);
    final ratio = usage.limit <= 0 ? 0.0 : (usage.remaining / usage.limit).clamp(0.0, 1.0);
    final stroke = switch (level) {
      UsageLevel.ok => c.secondary,
      UsageLevel.warn => c.accent,
      UsageLevel.critical => c.danger,
    };
    final border = switch (level) {
      UsageLevel.ok => c.border,
      UsageLevel.warn => c.accent.withValues(alpha: 0.6),
      UsageLevel.critical => c.dangerEmphasis.withValues(alpha: 0.5),
    };
    final sentence = level == UsageLevel.critical
        ? app.t('limitReached')
        : app.t('usageRemaining', {'remaining': usage.remaining, 'limit': usage.limit});

    return Semantics(
      key: const Key('usage-meter'),
      container: true,
      label: app.t('usageLabel'),
      value: sentence,
      excludeSemantics: true,
      child: Tooltip(
        message: sentence,
        triggerMode: TooltipTriggerMode.tap,
        showDuration: const Duration(seconds: 3),
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: minTapTarget, minWidth: minTapTarget),
          child: Center(
            child: Container(
              height: 36,
              padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s2 + 2),
              decoration: BoxDecoration(
                color: c.surface,
                borderRadius: BorderRadius.circular(AdvisuRadius.control),
                border: Border.all(color: border),
                boxShadow: context.advisu.shadows.xs,
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  TweenAnimationBuilder<double>(
                    tween: Tween(end: ratio),
                    duration: Motion.of(context).slow,
                    curve: AdvisuMotion.decelerate,
                    builder: (context, value, _) => CustomPaint(
                      size: const Size.square(AdvisuIconMetrics.sizeMd),
                      painter: _RingPainter(value: value, track: c.surfaceSunken, color: stroke),
                    ),
                  ),
                  const SizedBox(width: AdvisuSpace.s2),
                  Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(
                          text: '${usage.remaining}',
                          style: TextStyle(
                            fontWeight: FontWeight.w700,
                            color: level == UsageLevel.critical ? c.dangerEmphasis : c.foreground,
                          ),
                        ),
                        TextSpan(text: '/${usage.limit}', style: TextStyle(color: c.foregroundMuted)),
                      ],
                    ),
                    key: const Key('usage-count'),
                    style: AdvisuType.data.copyWith(fontSize: AdvisuType.caption.fontSize, height: 1),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter({required this.value, required this.track, required this.color});
  final double value;
  final Color track;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final radius = size.width / 2 - 1.5;
    final base = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3
      ..color = track;
    canvas.drawCircle(center, radius, base);
    if (value <= 0) return;
    canvas.drawArc(
      Rect.fromCircle(center: center, radius: radius),
      -math.pi / 2,
      2 * math.pi * value,
      false,
      base
        ..color = color
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.value != value || old.color != color || old.track != track;
}

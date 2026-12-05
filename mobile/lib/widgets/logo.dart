import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../design/motion.dart';
import '../design/svg_path.dart';
import '../design/theme.dart';
import '../design/tokens.dart';

/// Colour treatments of the mark (tokens.json `mark-*` and `inverse`).
enum MarkTone { brand, inverse }

// Geometry on a 64-unit grid, identical to frontend/src/components/brand/Logo.tsx:
// two leaves of an open book (the curriculum), the left leaf running out into a speech-bubble
// tail (advice, in conversation), and the mortarboard on the spine (the outcome).
const _leafL = 'M30 27.5C24.6 24.2 16.4 22.7 8.5 23.6V58.2L17.6 48.4C22.3 48.4 26.6 49.7 30 52.4Z';
const _leafR = 'M34 27.5C39.4 24.2 47.6 22.7 55.5 23.6V47.9C47.6 47 39.4 48.6 34 52.4Z';
const _capTop = 'M32 5.5 52 13.2 32 20.9 12 13.2Z';
const _capBand = 'M21.5 17.2V21.6C24.4 24.1 28 25.3 32 25.3S39.6 24.1 42.5 21.6V17.2L32 21.3Z';

final _pathLeafL = parseSvgPath(_leafL);
final _pathLeafR = parseSvgPath(_leafR);
final _pathCapTop = parseSvgPath(_capTop);
final _pathCapBand = parseSvgPath(_capBand);
final _pathTassel = parseSvgPath('M52 13.2V21.5');
final _pathBead = circlePath(52, 22.6, 1.9);

/// The adviSU mark with the web's motion vocabulary, driven by token durations and curves:
///
/// * [intro] — the book opens (leaves unfold from the spine) and the cap drops in, once;
/// * [thinking] — pages turn and the tassel swings while the assistant works;
/// * [scrollProgress] — 0…1, the cap lifts and the leaves spread as content scrolls;
/// * [interactive] — a press squashes the mark and tosses the cap, then it settles.
///
/// Under reduced motion (MediaQuery.disableAnimations) the mark is drawn at rest.
class BrandMark extends StatefulWidget {
  const BrandMark({
    super.key,
    this.size = 40,
    this.tone = MarkTone.brand,
    this.intro = false,
    this.thinking = false,
    this.scrollProgress,
    this.interactive = false,
    this.semanticLabel,
  });

  final double size;
  final MarkTone tone;
  final bool intro;
  final bool thinking;
  final ValueListenable<double>? scrollProgress;
  final bool interactive;

  /// Null makes the mark decorative (hidden from screen readers).
  final String? semanticLabel;

  @override
  State<BrandMark> createState() => _BrandMarkState();
}

class _BrandMarkState extends State<BrandMark> with TickerProviderStateMixin {
  // Intro: leaves open over `deliberate` (right leaf 90 ms later), cap drops from 220 ms.
  static const _introTotal = Duration(milliseconds: 720 + 220); // deliberate + cap delay
  late final AnimationController _intro = AnimationController(vsync: this, duration: _introTotal);
  late final AnimationController _think = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1500),
  );
  late final AnimationController _toss = AnimationController(vsync: this, duration: AdvisuMotion.deliberate);
  late final AnimationController _press = AnimationController(
    vsync: this,
    duration: AdvisuMotion.instant,
    reverseDuration: AdvisuMotion.moderate,
  );
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final motion = Motion.of(context);
    if (!_started) {
      _started = true;
      if (widget.intro && motion.ambient) {
        _intro.forward();
      } else {
        _intro.value = 1;
      }
    }
    _syncThinking(motion);
  }

  @override
  void didUpdateWidget(BrandMark old) {
    super.didUpdateWidget(old);
    if (old.thinking != widget.thinking) _syncThinking(Motion.of(context));
  }

  void _syncThinking(Motion motion) {
    if (widget.thinking && motion.ambient) {
      if (!_think.isAnimating) _think.repeat();
    } else if (_think.isAnimating || _think.value != 0) {
      _think
        ..stop()
        ..value = 0;
    }
  }

  void _onPressDown() {
    if (!Motion.of(context).ambient) return;
    _press.forward();
  }

  void _onPressUp() {
    if (!Motion.of(context).ambient) return;
    _press.reverse();
    _toss.forward(from: 0);
  }

  @override
  void dispose() {
    _intro.dispose();
    _think.dispose();
    _toss.dispose();
    _press.dispose();
    super.dispose();
  }

  _MarkColors _colors(BuildContext context) {
    if (widget.tone == MarkTone.inverse) {
      return const _MarkColors(
        leafA: AdvisuInverse.markLeafA,
        leafA2: AdvisuPalette.blue100,
        leafB: AdvisuInverse.markLeafB,
        cap: AdvisuInverse.markCap,
      );
    }
    final advisu = context.advisu;
    return _MarkColors(
      leafA: advisu.dark ? AdvisuPalette.blue300 : AdvisuPalette.blue600,
      leafA2: advisu.colors.markLeafA,
      leafB: advisu.colors.markLeafB,
      cap: advisu.colors.markCap,
    );
  }

  @override
  Widget build(BuildContext context) {
    final motion = Motion.of(context);
    final scroll = motion.ambient ? widget.scrollProgress : null;
    Widget mark = SizedBox.square(
      dimension: widget.size,
      child: CustomPaint(
        painter: _MarkPainter(
          colors: _colors(context),
          intro: _intro,
          think: _think,
          toss: _toss,
          scroll: scroll,
        ),
      ),
    );
    if (widget.interactive) {
      mark = ScaleTransition(
        scale: Tween<double>(begin: 1, end: 0.9).animate(
          CurvedAnimation(parent: _press, curve: AdvisuMotion.standard, reverseCurve: AdvisuMotion.spring),
        ),
        child: mark,
      );
      mark = Listener(
        onPointerDown: (_) => _onPressDown(),
        onPointerUp: (_) => _onPressUp(),
        onPointerCancel: (_) => _press.reverse(),
        child: mark,
      );
    }
    if (widget.semanticLabel == null) return ExcludeSemantics(child: mark);
    return Semantics(label: widget.semanticLabel, image: true, child: mark);
  }
}

@immutable
class _MarkColors {
  const _MarkColors({required this.leafA, required this.leafA2, required this.leafB, required this.cap});
  final Color leafA, leafA2, leafB, cap;

  @override
  bool operator ==(Object other) =>
      other is _MarkColors && other.leafA == leafA && other.leafA2 == leafA2 && other.leafB == leafB && other.cap == cap;

  @override
  int get hashCode => Object.hash(leafA, leafA2, leafB, cap);
}

double _interval(double t, int beginMs, int lengthMs, int totalMs, Curve curve) {
  final begin = beginMs / totalMs;
  final end = (beginMs + lengthMs) / totalMs;
  if (t <= begin) return 0;
  if (t >= end) return 1;
  return curve.transform((t - begin) / (end - begin));
}

/// Keyframe helper: piecewise-linear values over 0…1 eased per segment by [curve].
double _keyframes(double t, List<(double, double)> frames, [Curve curve = Curves.easeInOut]) {
  for (var i = 0; i < frames.length - 1; i++) {
    final (t0, v0) = frames[i];
    final (t1, v1) = frames[i + 1];
    if (t <= t1) {
      final local = t1 == t0 ? 1.0 : ((t - t0) / (t1 - t0)).clamp(0.0, 1.0);
      return v0 + (v1 - v0) * curve.transform(local);
    }
  }
  return frames.last.$2;
}

class _MarkPainter extends CustomPainter {
  _MarkPainter({
    required this.colors,
    required this.intro,
    required this.think,
    required this.toss,
    required this.scroll,
  }) : super(repaint: Listenable.merge([intro, think, toss, ?scroll]));

  final _MarkColors colors;
  final Animation<double> intro;
  final Animation<double> think;
  final Animation<double> toss;
  final ValueListenable<double>? scroll;

  static const _deg = math.pi / 180;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 64);
    const total = 940;
    final i = intro.value;
    final p = (scroll?.value ?? 0).clamp(0.0, 1.0);
    final thinking = think.value;
    final thinkingOn = think.isAnimating;

    // Leaves: open from the spine (scaleX 0.08 → 1, `deliberate`/decelerate), fading in over the
    // first 40 %; the right leaf follows 90 ms later.
    final openL = _interval(i, 0, 720, total, AdvisuMotion.decelerate);
    final openR = _interval(i, 90, 720, total, AdvisuMotion.decelerate);
    final fadeL = _interval(i, 0, 288, total, Curves.linear);
    final fadeR = _interval(i, 90, 288, total, Curves.linear);
    final pageL = thinkingOn ? _keyframes(thinking, [(0, 1), (0.45, 0.72), (1, 1)], AdvisuMotion.standard) : 1.0;
    final pageR = thinkingOn
        ? _keyframes((thinking + 0.5) % 1, [(0, 1), (0.45, 0.72), (1, 1)], AdvisuMotion.standard)
        : 1.0;

    final leafAPaint = Paint()
      ..shader = LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: [colors.leafA, colors.leafA2],
      ).createShader(const Rect.fromLTRB(8, 24, 30, 54));

    _layer(
      canvas,
      origin: const Offset(30, 40.45),
      translate: Offset(-2.5 * p, 0),
      rotate: -4 * p * _deg,
      scaleX: (0.08 + 0.92 * openL) * pageL,
      opacity: fadeL,
      draw: () => canvas.drawPath(_pathLeafL, leafAPaint),
    );
    _layer(
      canvas,
      origin: const Offset(34, 37.5),
      translate: Offset(2.5 * p, 0),
      rotate: 4 * p * _deg,
      scaleX: (0.08 + 0.92 * openR) * pageR,
      opacity: fadeR,
      draw: () => canvas.drawPath(_pathLeafR, Paint()..color = colors.leafB),
    );

    // Cap: drops in (translateY -14 → 0, rotate -18° → 0) from 220 ms; tosses on press;
    // bobs while thinking; lifts with scroll progress.
    final drop = _interval(i, 220, 720, total, AdvisuMotion.spring);
    final dropFade = _interval(i, 220, 288, total, Curves.linear);
    final tossT = toss.isAnimating ? toss.value : 0.0;
    final tossY = _keyframes(tossT, [(0, 0), (0.35, -9), (0.7, 1), (1, 0)], AdvisuMotion.standard);
    final tossR = _keyframes(tossT, [(0, 0), (0.35, -16), (0.7, 4), (1, 0)], AdvisuMotion.standard);
    final bob = thinkingOn ? _keyframes(thinking, [(0, 0), (0.5, -3), (1, 0)]) : 0.0;
    final swing = thinkingOn ? _keyframes(thinking, [(0, -14), (0.5, 14), (1, -14)]) : 0.0;

    final capPaint = Paint()..color = colors.cap;
    _layer(
      canvas,
      origin: const Offset(32, 25.3),
      translate: Offset(0, -14 * (1 - drop) + tossY + bob - 10 * p),
      rotate: (-18 * (1 - drop) + tossR - 14 * p) * _deg,
      opacity: dropFade,
      draw: () {
        canvas
          ..drawPath(_pathCapTop, capPaint)
          ..drawPath(_pathCapBand, Paint()..color = colors.cap.withValues(alpha: colors.cap.a * 0.82));
        _layer(
          canvas,
          origin: const Offset(52, 13.2),
          rotate: (swing + 22 * p) * _deg,
          draw: () {
            canvas
              ..drawPath(
                _pathTassel,
                Paint()
                  ..color = colors.cap
                  ..style = PaintingStyle.stroke
                  ..strokeWidth = 2.2
                  ..strokeCap = StrokeCap.round,
              )
              ..drawPath(_pathBead, capPaint);
          },
        );
      },
    );
  }

  void _layer(
    Canvas canvas, {
    required Offset origin,
    required VoidCallback draw,
    Offset translate = Offset.zero,
    double rotate = 0,
    double scaleX = 1,
    double opacity = 1,
  }) {
    if (opacity <= 0) return;
    if (opacity < 1) {
      canvas.saveLayer(null, Paint()..color = Color.fromRGBO(0, 0, 0, opacity));
    } else {
      canvas.save();
    }
    canvas
      ..translate(origin.dx + translate.dx, origin.dy + translate.dy)
      ..rotate(rotate)
      ..scale(scaleX, 1)
      ..translate(-origin.dx, -origin.dy);
    draw();
    canvas.restore();
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.colors != colors || old.scroll != scroll;
}

/// "advi" in the foreground colour and "SU" in primary-emphasis (inverse: white + blue-300),
/// display face, weight 800, tracking −4 %.
class Wordmark extends StatelessWidget {
  const Wordmark({super.key, this.fontSize = 22, this.tone = MarkTone.brand});
  final double fontSize;
  final MarkTone tone;

  @override
  Widget build(BuildContext context) {
    final colors = context.colors;
    final style = AdvisuType.displaySm.copyWith(
      fontSize: fontSize,
      height: 1,
      letterSpacing: -fontSize * 0.04,
    );
    final inverse = tone == MarkTone.inverse;
    return Text.rich(
      TextSpan(
        children: [
          TextSpan(text: 'advi', style: style.copyWith(color: inverse ? AdvisuInverse.foreground : colors.foreground)),
          TextSpan(text: 'SU', style: style.copyWith(color: inverse ? AdvisuPalette.blue300 : colors.primaryEmphasis)),
        ],
      ),
      textScaler: TextScaler.noScaling,
      semanticsLabel: 'adviSU',
    );
  }
}

/// Mark + wordmark lockup. The lockup is one semantic node named [semanticLabel].
class Logo extends StatelessWidget {
  const Logo({
    super.key,
    this.markSize = 36,
    this.fontSize = 22,
    this.tone = MarkTone.brand,
    this.intro = false,
    this.thinking = false,
    this.interactive = false,
    this.scrollProgress,
    this.semanticLabel = 'adviSU',
  });

  final double markSize;
  final double fontSize;
  final MarkTone tone;
  final bool intro;
  final bool thinking;
  final bool interactive;
  final ValueListenable<double>? scrollProgress;
  final String semanticLabel;

  @override
  Widget build(BuildContext context) => Semantics(
    label: semanticLabel,
    container: true,
    excludeSemantics: true,
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        BrandMark(
          size: markSize,
          tone: tone,
          intro: intro,
          thinking: thinking,
          interactive: interactive,
          scrollProgress: scrollProgress,
        ),
        SizedBox(width: markSize * 0.28),
        Wordmark(fontSize: fontSize, tone: tone),
      ],
    ),
  );
}

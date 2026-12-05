import 'package:flutter/material.dart';

import '../theme.dart';

/// The adviSU mark, drawn from the same 64×64 geometry as the web SVG
/// (frontend/src/components/brand/Logo.tsx) so both platforms share one vector.
class LogoMark extends StatelessWidget {
  const LogoMark({super.key, this.size = 40});
  final double size;

  @override
  Widget build(BuildContext context) {
    final ink = Theme.of(context).brightness == Brightness.dark
        ? const Color(0xFFF1F5FA)
        : Brand.ink;
    return SizedBox.square(
      dimension: size,
      child: CustomPaint(painter: _MarkPainter(ink), size: Size.square(size)),
    );
  }
}

class _MarkPainter extends CustomPainter {
  _MarkPainter(this.ink);
  final Color ink;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 64);
    final left = Path()
      ..moveTo(31, 21)
      ..relativeCubicTo(-6, -4.4, -15.5, -5.4, -23, -3.5)
      ..lineTo(8, 47)
      ..relativeCubicTo(7.5, -1.9, 17, -0.9, 23, 3.5)
      ..close();
    canvas.drawPath(
      left,
      Paint()
        ..shader = const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Brand.teal, Brand.amber],
        ).createShader(const Rect.fromLTWH(8, 17, 23, 34)),
    );
    final right = Path()
      ..moveTo(33, 21)
      ..relativeCubicTo(6, -4.4, 15.5, -5.4, 23, -3.5)
      ..lineTo(56, 47)
      ..relativeCubicTo(-7.5, -1.9, -17, -0.9, -23, 3.5)
      ..close();
    canvas.drawPath(right, Paint()..color = ink);
    final tail = Path()
      ..moveTo(11, 48.5)
      ..lineTo(11, 59)
      ..lineTo(20.3, 48.7)
      ..close();
    canvas.drawPath(tail, Paint()..color = Brand.teal);
    final cap = Path()
      ..moveTo(46, 3)
      ..lineTo(61, 9.3)
      ..lineTo(46, 15.6)
      ..lineTo(31, 9.3)
      ..close();
    canvas.drawPath(cap, Paint()..color = Brand.amber);
    final band = Path()
      ..moveTo(38, 14.6)
      ..lineTo(38, 19.2)
      ..relativeCubicTo(4.1, 2.8, 11.9, 2.8, 16, 0)
      ..lineTo(54, 14.6)
      ..lineTo(46, 18)
      ..close();
    canvas.drawPath(band, Paint()..color = Brand.amber.withValues(alpha: 0.78));
    canvas.drawLine(
      const Offset(59.3, 10.5),
      const Offset(59.3, 19),
      Paint()
        ..color = Brand.amber
        ..strokeWidth = 2
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_MarkPainter oldDelegate) => oldDelegate.ink != ink;
}

/// "advi" in ink, "SU" in the brand gradient.
class Wordmark extends StatelessWidget {
  const Wordmark({super.key, this.fontSize = 26});
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    final style = TextStyle(
      fontSize: fontSize,
      fontWeight: FontWeight.w800,
      letterSpacing: -fontSize * 0.035,
      height: 1,
    );
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          'advi',
          style: style.copyWith(color: Theme.of(context).colorScheme.onSurface),
        ),
        ShaderMask(
          shaderCallback: (rect) => Brand.gradient.createShader(rect),
          blendMode: BlendMode.srcIn,
          child: Text('SU', style: style.copyWith(color: Colors.white)),
        ),
      ],
    );
  }
}

class Logo extends StatelessWidget {
  const Logo({super.key, this.markSize = 40, this.fontSize = 26});
  final double markSize;
  final double fontSize;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      LogoMark(size: markSize),
      const SizedBox(width: 10),
      Wordmark(fontSize: fontSize),
    ],
  );
}

/// Small uppercase label used above headlines and fields.
class Eyebrow extends StatelessWidget {
  const Eyebrow(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) =>
      Text(text.toUpperCase(), style: Theme.of(context).textTheme.labelSmall);
}

/// A progress bar filled with the brand gradient.
class BrandProgress extends StatelessWidget {
  const BrandProgress({super.key, required this.value, this.height = 8});
  final double value;
  final double height;

  @override
  Widget build(BuildContext context) {
    final track = Theme.of(context).colorScheme.surfaceContainerHighest;
    return ClipRRect(
      borderRadius: BorderRadius.circular(height),
      child: Container(
        height: height,
        color: track,
        alignment: Alignment.centerLeft,
        child: FractionallySizedBox(
          widthFactor: value.clamp(0, 1).toDouble(),
          child: const DecoratedBox(
            decoration: BoxDecoration(gradient: Brand.gradient),
            child: SizedBox.expand(),
          ),
        ),
      ),
    );
  }
}

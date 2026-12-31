import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../core/theme.dart';

/// Minimal line chart used for equity curves.
class LineChart extends StatelessWidget {
  final List<double> values;
  final double height;
  final Color color;

  const LineChart({
    super.key,
    required this.values,
    this.height = 120,
    this.color = AppColors.accent,
  });

  @override
  Widget build(BuildContext context) {
    if (values.length < 2) return const SizedBox.shrink();
    return SizedBox(
      height: height,
      width: double.infinity,
      child: CustomPaint(painter: _LinePainter(values, color)),
    );
  }
}

class _LinePainter extends CustomPainter {
  final List<double> values;
  final Color color;
  _LinePainter(this.values, this.color);

  @override
  void paint(Canvas canvas, Size size) {
    if (values.length < 2) return;
    double lo = values.reduce(math.min);
    double hi = values.reduce(math.max);
    if (hi <= lo) hi = lo + 1;
    final double w = size.width;
    final double h = size.height;

    final grid = Paint()
      ..color = AppColors.border.withOpacity(0.5)
      ..strokeWidth = 0.6;
    canvas.drawLine(Offset(0, h * 0.25), Offset(w, h * 0.25), grid);
    canvas.drawLine(Offset(0, h * 0.75), Offset(w, h * 0.75), grid);

    final path = Path();
    final fill = Path();
    for (var i = 0; i < values.length; i++) {
      final x = w * i / (values.length - 1);
      final y = h - (values[i] - lo) / (hi - lo) * h;
      if (i == 0) {
        path.moveTo(x, y);
        fill.moveTo(x, h);
        fill.lineTo(x, y);
      } else {
        path.lineTo(x, y);
        fill.lineTo(x, y);
      }
    }
    fill.lineTo(w, h);
    fill.close();
    canvas.drawPath(fill, Paint()..color = color.withOpacity(0.12));
    canvas.drawPath(
      path,
      Paint()
        ..color = color
        ..strokeWidth = 2
        ..style = PaintingStyle.stroke
        ..strokeJoin = StrokeJoin.round,
    );
  }

  @override
  bool shouldRepaint(covariant _LinePainter oldDelegate) =>
      oldDelegate.values != values || oldDelegate.color != color;
}

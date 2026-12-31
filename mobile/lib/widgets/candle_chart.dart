import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../core/format.dart';
import '../core/theme.dart';

/// Interactive candlestick chart with volume bars.
/// Tap a candle to see OHLC · drag to pan · pinch to zoom · double-tap to reset.
class CandleChart extends StatefulWidget {
  final List<List<double>> candles; // [ts, open, high, low, close, volume]
  final double height;

  const CandleChart({super.key, required this.candles, this.height = 250});

  @override
  State<CandleChart> createState() => _CandleChartState();
}

class _CandleChartState extends State<CandleChart> {
  int? _selectedIndex;
  double _visibleCount = 70;
  int _barsFromEnd = 0;
  double _width = 320;
  double _panAccum = 0;
  double _scaleStartVisible = 70;

  void _selectAt(Offset pos, int start, int sliceLength) {
    if (sliceLength <= 0) return;
    final idx = (pos.dx / _width * sliceLength).floor().clamp(0, sliceLength - 1);
    setState(() => _selectedIndex = start + idx);
  }

  @override
  Widget build(BuildContext context) {
    final all = widget.candles;
    if (all.isEmpty) {
      return SizedBox(
        height: widget.height,
        child: const Center(child: Text('—', style: TextStyle(color: AppColors.muted))),
      );
    }
    final total = all.length;
    final visible = _visibleCount.round().clamp(12, total);
    final end = (total - _barsFromEnd).clamp(visible, total);
    final start = (end - visible).clamp(0, total);
    final slice = all.sublist(start, end);
    final selected = (_selectedIndex != null && _selectedIndex! >= start && _selectedIndex! < end)
        ? _selectedIndex! - start
        : null;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          height: widget.height,
          child: LayoutBuilder(
            builder: (context, constraints) {
              _width = constraints.maxWidth;
              return GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTapDown: (d) => _selectAt(d.localPosition, start, slice.length),
                onDoubleTap: () => setState(() {
                  _selectedIndex = null;
                  _barsFromEnd = 0;
                  _visibleCount = 70;
                }),
                onScaleStart: (_) {
                  _scaleStartVisible = _visibleCount;
                  _panAccum = 0;
                },
                onScaleUpdate: (d) {
                  if (d.pointerCount > 1) {
                    setState(() {
                      _visibleCount = (_scaleStartVisible / d.horizontalScale)
                          .clamp(20, math.min(180, total).toDouble());
                    });
                  } else {
                    final barW = _width / slice.length;
                    if (barW <= 0) return;
                    _panAccum += d.focalPointDelta.dx;
                    final shift = (_panAccum / barW).truncate();
                    if (shift != 0) {
                      _panAccum -= shift * barW;
                      setState(() {
                        _barsFromEnd =
                            (_barsFromEnd + shift).clamp(0, math.max(0, total - visible));
                      });
                    }
                  }
                },
                child: CustomPaint(
                  size: Size(constraints.maxWidth, widget.height),
                  painter: _CandlePainter(slice, selectedIndex: selected),
                ),
              );
            },
          ),
        ),
        const SizedBox(height: 6),
        if (selected != null && selected < slice.length)
          Wrap(
            spacing: 10,
            runSpacing: 2,
            children: [
              Text('O ${fmtPrice(slice[selected][1])}', style: _infoStyle),
              Text('H ${fmtPrice(slice[selected][2])}', style: _infoStyle),
              Text('L ${fmtPrice(slice[selected][3])}', style: _infoStyle),
              Text('C ${fmtPrice(slice[selected][4])}', style: _infoStyle),
              Text('V ${fmtCompact(slice[selected][5])}', style: _infoStyle),
            ],
          ),
      ],
    );
  }
}

const TextStyle _infoStyle = TextStyle(fontSize: 11.5, color: AppColors.muted);

class _CandlePainter extends CustomPainter {
  final List<List<double>> candles;
  final int? selectedIndex;

  _CandlePainter(this.candles, {this.selectedIndex});

  @override
  void paint(Canvas canvas, Size size) {
    if (candles.isEmpty) return;
    const double padTop = 8;
    const double padBottom = 4;
    final double volumeHeight = size.height * 0.18;
    final double chartBottom = size.height - volumeHeight - padBottom;
    final double chartHeight = chartBottom - padTop;
    if (chartHeight <= 0) return;

    double hi = candles.map((c) => c[2]).reduce(math.max);
    double lo = candles.map((c) => c[3]).reduce(math.min);
    if (hi <= lo) hi = lo + 1;
    final pad = (hi - lo) * 0.05;
    hi += pad;
    lo -= pad;
    double maxVol = candles.map((c) => c[5]).reduce(math.max);
    if (maxVol <= 0) maxVol = 1;

    final barW = size.width / candles.length;
    final bodyW = math.max(1.5, barW * 0.62);

    double yOf(double price) => padTop + chartHeight * (hi - price) / (hi - lo);

    final gridPaint = Paint()
      ..color = AppColors.border.withOpacity(0.55)
      ..strokeWidth = 0.6;
    for (var i = 0; i <= 4; i++) {
      final y = padTop + chartHeight * i / 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), gridPaint);
      final price = hi - (hi - lo) * i / 4;
      _text(canvas, price.toStringAsFixed(price >= 100 ? 1 : 4), Offset(4, y - 12),
          AppColors.muted, 9.5);
    }

    for (var i = 0; i < candles.length; i++) {
      final c = candles[i];
      final open = c[1], high = c[2], low = c[3], close = c[4], vol = c[5];
      final bull = close >= open;
      final color = bull ? AppColors.bull : AppColors.bear;
      final x = barW * (i + 0.5);

      canvas.drawLine(
        Offset(x, yOf(high)),
        Offset(x, yOf(low)),
        Paint()
          ..color = color
          ..strokeWidth = 1,
      );
      final top = yOf(math.max(open, close));
      final bottom = yOf(math.min(open, close));
      final rect = Rect.fromLTRB(x - bodyW / 2, top, x + bodyW / 2, math.max(bottom, top + 1.0));
      canvas.drawRect(rect, Paint()..color = color);

      final vh = (vol / maxVol) * (volumeHeight - 6);
      final vr = Rect.fromLTRB(
        x - bodyW / 2,
        size.height - padBottom - vh,
        x + bodyW / 2,
        size.height - padBottom,
      );
      canvas.drawRect(vr, Paint()..color = color.withOpacity(0.45));
    }

    if (selectedIndex != null && selectedIndex! >= 0 && selectedIndex! < candles.length) {
      final i = selectedIndex!;
      final x = barW * (i + 0.5);
      final c = candles[i];
      final cross = Paint()
        ..color = AppColors.accent.withOpacity(0.7)
        ..strokeWidth = 1;
      canvas.drawLine(Offset(x, padTop), Offset(x, size.height - padBottom), cross);
      final yClose = yOf(c[4]);
      canvas.drawLine(Offset(0, yClose), Offset(size.width, yClose), cross);
      _text(canvas, c[4].toStringAsFixed(c[4] >= 100 ? 2 : 4),
          Offset(size.width - 70, yClose - 12), AppColors.accent, 10);
    }
  }

  void _text(Canvas canvas, String text, Offset offset, Color color, double fontSize) {
    final tp = TextPainter(
      text: TextSpan(text: text, style: TextStyle(color: color, fontSize: fontSize)),
      textDirection: TextDirection.ltr,
    )..layout();
    tp.paint(canvas, offset);
  }

  @override
  bool shouldRepaint(covariant _CandlePainter oldDelegate) =>
      oldDelegate.candles != candles || oldDelegate.selectedIndex != selectedIndex;
}

import 'dart:convert';

import 'package:flutter/material.dart';

import '../core/theme.dart';
import '../services/vst_demo_api.dart';

class VstDemoScreen extends StatefulWidget {
  const VstDemoScreen({super.key});

  @override
  State<VstDemoScreen> createState() => _VstDemoScreenState();
}

class _VstDemoScreenState extends State<VstDemoScreen> {
  final _api = VstDemoApi();
  final _baseUrl = TextEditingController();
  final _token = TextEditingController();
  final _quantity = TextEditingController(text: '0.001');
  final _claimAmount = TextEditingController(text: '10000');
  final _orderId = TextEditingController();
  final _positionId = TextEditingController();

  String _symbol = 'BTC-USDT';
  String _side = 'BUY';
  String _lookupSymbol = 'BTC-USDT';
  bool _busy = false;
  bool _tokenVisible = false;
  String? _error;
  Map<String, dynamic>? _status;
  Map<String, dynamic>? _balance;
  Map<String, dynamic>? _positions;
  Map<String, dynamic>? _lastAction;
  Map<String, dynamic>? _order;
  Map<String, dynamic>? _history;

  bool get _arabic => Localizations.localeOf(context).languageCode == 'ar';
  String _t(String en, String ar) => _arabic ? ar : en;

  @override
  void initState() {
    super.initState();
    // The backend URL is intentionally entered here; the access token is
    // memory-only and is never persisted to SharedPreferences.
  }

  @override
  void dispose() {
    _api.close();
    _baseUrl.dispose();
    _token.dispose();
    _quantity.dispose();
    _claimAmount.dispose();
    _orderId.dispose();
    _positionId.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _refresh() => _run(() async {
        final base = _baseUrl.text.trim();
        final status = await _api.status(base);
        Map<String, dynamic>? balance;
        Map<String, dynamic>? positions;
        if (status['enabled'] == true && _token.text.trim().isNotEmpty) {
          balance = await _api.balance(base, _token.text);
          positions = await _api.positions(base, _token.text);
        }
        if (!mounted) return;
        setState(() {
          _status = status;
          _balance = balance;
          _positions = positions;
        });
      });

  Future<bool> _confirm(String title, String body) async =>
      await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(title),
          content: Text(body),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(_t('Cancel', 'إلغاء')),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(_t('Confirm demo action', 'تأكيد العملية التجريبية')),
            ),
          ],
        ),
      ) ??
      false;

  Future<void> _claim() async {
    final amount = int.tryParse(_claimAmount.text.trim());
    if (amount == null || amount < 1000 || amount > 100000) {
      setState(() => _error = _t('Amount must be 1,000–100,000 VST.', 'المبلغ يجب أن يكون بين ١٠٠٠ و١٠٠٠٠٠ VST.'));
      return;
    }
    if (!await _confirm(
      _t('Claim demo funds?', 'طلب رصيد تجريبي؟'),
      _t('This requests virtual VST funds only. No real money is involved.', 'سيتم طلب رصيد افتراضي VST فقط، دون أموال حقيقية.'),
    )) return;
    await _run(() async {
      final result = await _api.claim(_baseUrl.text, _token.text, amount);
      if (mounted) setState(() => _lastAction = result);
      await _refreshAfterAction();
    });
  }

  Future<void> _placeOrder() async {
    final quantity = double.tryParse(_quantity.text.trim());
    if (quantity == null || !quantity.isFinite || quantity <= 0 || quantity > 10) {
      setState(() => _error = _t('Quantity must be greater than 0 and at most 10.', 'الكمية يجب أن تكون أكبر من صفر ولا تتجاوز 10.'));
      return;
    }
    if (!await _confirm(
      _t('Place demo market order?', 'تنفيذ أمر سوق تجريبي؟'),
      _t('$_side $_symbol · $quantity. This is a VST demo order, not a live trade.', '$_side $_symbol · $quantity. هذا أمر تجريبي VST وليس تداولاً حقيقياً.'),
    )) return;
    await _run(() async {
      final result = await _api.placeOrder(
        _baseUrl.text,
        _token.text,
        symbol: _symbol,
        side: _side,
        quantity: quantity,
      );
      if (mounted) setState(() => _lastAction = result);
      await _refreshAfterAction();
    });
  }

  Future<void> _refreshAfterAction() async {
    try {
      final status = await _api.status(_baseUrl.text);
      final balance = await _api.balance(_baseUrl.text, _token.text);
      final positions = await _api.positions(_baseUrl.text, _token.text);
      if (mounted) {
        setState(() {
          _status = status;
          _balance = balance;
          _positions = positions;
        });
      }
    } catch (_) {
      // Do not turn a successful write into an apparent failed order: retrying
      // a market order after a failed follow-up read could duplicate exposure.
      if (mounted) {
        setState(() => _error = _t(
          'Action was submitted, but account refresh failed. Check order status before retrying.',
          'تم إرسال العملية، لكن تعذّر تحديث الحساب. تحقّق من حالة الأمر قبل إعادة المحاولة.',
        ));
      }
    }
  }

  Future<void> _loadHistory() => _run(() async {
        final result = await _api.orderHistory(
          _baseUrl.text,
          _token.text,
          symbol: _lookupSymbol,
          limit: 50,
        );
        if (mounted) setState(() => _history = result);
      });

  Future<void> _loadHistory() => _run(() async {
        final result = await _api.orderHistory(
          _baseUrl.text,
          _token.text,
          symbol: _lookupSymbol,
          limit: 50,
        );
        if (mounted) setState(() => _history = result);
      });

  Future<void> _closePosition() async {
    final id = _positionId.text.trim();
    final numericId = int.tryParse(id);
    if (numericId == null || id.isEmpty || id.length > 24) {
      setState(() => _error = _t(
        'Enter a numeric position ID from the positions list.',
        'أدخل معرّف مركز رقمي من قائمة المراكز.',
      ));
      return;
    }
    if (!await _confirm(
      _t('Close this demo position?', 'إغلاق هذا المركز التجريبي؟'),
      _t(
        'Only position ID $id will be submitted for market close on BingX VST. This cannot be undone.',
        'سيتم إرسال طلب إغلاق سوق للمركز ذي المعرّف $id فقط على BingX VST. لا يمكن التراجع عن ذلك.',
      ),
    )) return;
    await _run(() async {
      final result = await _api.closePosition(
        _baseUrl.text,
        _token.text,
        positionId: id,
      );
      if (mounted) setState(() => _lastAction = result);
      await _refreshAfterAction();
    });
  }

  Future<void> _lookupOrder() => _run(() async {
        final id = _orderId.text.trim();
        if (id.isEmpty) throw const VstApiException('Enter an order ID');
        final result = await _api.orderStatus(
          _baseUrl.text,
          _token.text,
          symbol: _lookupSymbol,
          orderId: id,
        );
        if (mounted) setState(() => _order = result);
      });

  Widget _section(String title, Widget child) => Card(
        color: AppColors.card,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: const TextStyle(fontWeight: FontWeight.w800)),
              const SizedBox(height: 10),
              child,
            ],
          ),
        ),
      );

  Widget _json(Map<String, dynamic>? value) {
    if (value == null) {
      return Text(_t('Not loaded', 'لم يتم الجلب بعد'),
          style: const TextStyle(color: AppColors.muted));
    }
    return SelectableText(
      const JsonEncoder.withIndent('  ').convert(value),
      style: const TextStyle(fontSize: 11, height: 1.35),
    );
  }

  @override
  Widget build(BuildContext context) {
    final enabled = _status?['enabled'] == true;
    return Scaffold(
      appBar: AppBar(
        title: Text(_t('BingX VST Demo', 'تجريبي BingX VST')),
        actions: [
          IconButton(
            onPressed: _busy ? null : _refresh,
            icon: const Icon(Icons.refresh),
            tooltip: _t('Refresh', 'تحديث'),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 28),
        children: [
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: AppColors.accent.withOpacity(0.10),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: AppColors.accent.withOpacity(0.35)),
            ),
            child: Text(
              _t(
                'DEMO ONLY · Virtual funds · No live trading endpoint exists in this app.',
                'تجريبي فقط · أموال افتراضية · لا يوجد في التطبيق اتصال تداول حقيقي.',
              ),
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12),
            ),
          ),
          const SizedBox(height: 10),
          _section(
            _t('Backend connection', 'اتصال الخادم'),
            Column(
              children: [
                TextField(
                  controller: _baseUrl,
                  keyboardType: TextInputType.url,
                  decoration: InputDecoration(
                    labelText: _t('Backend URL', 'رابط الخادم'),
                    hintText: 'http://192.168.1.10:8000',
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _token,
                  obscureText: !_tokenVisible,
                  onChanged: (_) => setState(() {}),
                  decoration: InputDecoration(
                    labelText: _t('VST backend access token', 'رمز الوصول لخادم VST'),
                    helperText: _t('Memory only: not saved on this device.', 'يبقى بالذاكرة فقط ولا يُحفظ على الهاتف.'),
                    suffixIcon: IconButton(
                      onPressed: () => setState(() => _tokenVisible = !_tokenVisible),
                      icon: Icon(_tokenVisible ? Icons.visibility_off : Icons.visibility),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: _busy ? null : _refresh,
                    icon: const Icon(Icons.link),
                    label: Text(_t('Connect and load demo account', 'اتصال وجلب الحساب التجريبي')),
                  ),
                ),
              ],
            ),
          ),
          if (_busy) const LinearProgressIndicator(),
          if (_error != null)
            Card(
              color: AppColors.bear.withOpacity(0.12),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Text(_error!, style: const TextStyle(color: AppColors.bear)),
              ),
            ),
          _section(
            _t('Demo API status', 'حالة واجهة التداول التجريبي'),
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(enabled ? Icons.check_circle : Icons.info_outline,
                        color: enabled ? AppColors.bull : AppColors.muted),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(enabled
                          ? _t('VST enabled on backend', 'VST مفعّل على الخادم')
                          : _t('Not enabled / not configured', 'غير مفعّل أو غير مُعدّ')),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                _json(_status),
              ],
            ),
          ),
          _section(_t('Account balance', 'رصيد الحساب'), _json(_balance)),
          _section(_t('Open positions', 'المراكز المفتوحة'), _json(_positions)),
          _section(
            _t('Claim virtual funds', 'طلب رصيد افتراضي'),
            Column(
              children: [
                TextField(
                  controller: _claimAmount,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: _t('Amount (1,000–100,000 VST)', 'المبلغ (١٠٠٠–١٠٠٠٠٠ VST)'),
                  ),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: OutlinedButton(
                    onPressed: _busy || !enabled || _token.text.trim().isEmpty ? null : _claim,
                    child: Text(_t('Request demo funds', 'طلب رصيد تجريبي')),
                  ),
                ),
              ],
            ),
          ),
          _section(
            _t('Place demo market order', 'تنفيذ أمر سوق تجريبي'),
            Column(
              children: [
                DropdownButtonFormField<String>(
                  value: _symbol,
                  decoration: InputDecoration(labelText: _t('Symbol', 'الزوج')),
                  items: const [
                    DropdownMenuItem(value: 'BTC-USDT', child: Text('BTC-USDT')),
                    DropdownMenuItem(value: 'ETH-USDT', child: Text('ETH-USDT')),
                  ],
                  onChanged: (v) => setState(() => _symbol = v ?? 'BTC-USDT'),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  value: _side,
                  decoration: InputDecoration(labelText: _t('Side', 'الاتجاه')),
                  items: const [
                    DropdownMenuItem(value: 'BUY', child: Text('BUY')),
                    DropdownMenuItem(value: 'SELL', child: Text('SELL')),
                  ],
                  onChanged: (v) => setState(() => _side = v ?? 'BUY'),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _quantity,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(labelText: _t('Quantity', 'الكمية')),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _busy || !enabled || _token.text.trim().isEmpty ? null : _placeOrder,
                    child: Text(_t('Place VST demo order', 'تنفيذ أمر VST تجريبي')),
                  ),
                ),
                Text(
                  _t('Backend hard limit: 25 USDT notional per order. Market orders only.', 'حد الخادم: قيمة 25 USDT كحد أقصى لكل أمر. أوامر سوق فقط.'),
                  style: const TextStyle(fontSize: 11, color: AppColors.muted),
                ),
              ],
            ),
          ),
          _section(
            _t('Order history (last 7 days)', 'سجل الأوامر (آخر ٧ أيام)'),
            Column(
              children: [
                DropdownButtonFormField<String>(
                  value: _lookupSymbol,
                  decoration: InputDecoration(labelText: _t('History symbol', 'زوج السجل')),
                  items: const [
                    DropdownMenuItem(value: 'BTC-USDT', child: Text('BTC-USDT')),
                    DropdownMenuItem(value: 'ETH-USDT', child: Text('ETH-USDT')),
                  ],
                  onChanged: (v) => setState(() => _lookupSymbol = v ?? 'BTC-USDT'),
                ),
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: _busy || _token.text.trim().isEmpty ? null : _loadHistory,
                  child: Text(_t('Load order history', 'جلب سجل الأوامر')),
                ),
                _json(_history),
              ],
            ),
          ),
          _section(
            _t('Close one demo position', 'إغلاق مركز تجريبي واحد'),
            Column(
              children: [
                Text(
                  _t('Copy the exact numeric positionId from Open positions above. This closes only that position at market price.', 'انسخ positionId الرقمي كما هو من قائمة المراكز أعلاه. سيتم إغلاق هذا المركز وحده بسعر السوق.'),
                  style: const TextStyle(fontSize: 11, color: AppColors.muted),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _positionId,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(labelText: _t('Position ID', 'معرّف المركز')),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: OutlinedButton(
                    onPressed: _busy || !enabled || _token.text.trim().isEmpty ? null : _closePosition,
                    child: Text(_t('Close this VST position', 'إغلاق هذا المركز التجريبي')),
                  ),
                ),
              ],
            ),
          ),
          _section(
            _t('Check order status', 'التحقق من حالة الأمر'),
            Column(
              children: [
                TextField(
                  controller: _orderId,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(labelText: _t('Order ID', 'معرّف الأمر')),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  value: _lookupSymbol,
                  decoration: InputDecoration(labelText: _t('Order symbol', 'زوج الأمر')),
                  items: const [
                    DropdownMenuItem(value: 'BTC-USDT', child: Text('BTC-USDT')),
                    DropdownMenuItem(value: 'ETH-USDT', child: Text('ETH-USDT')),
                  ],
                  onChanged: (v) => setState(() => _lookupSymbol = v ?? 'BTC-USDT'),
                ),
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: _busy || _token.text.trim().isEmpty ? null : _lookupOrder,
                  child: Text(_t('Query order', 'استعلام عن الأمر')),
                ),
                _json(_order),
              ],
            ),
          ),
          if (_lastAction != null)
            _section(_t('Last action response', 'نتيجة آخر عملية'), _json(_lastAction)),
          const SizedBox(height: 8),
          Text(
            _t(
              'Order history is limited to the selected BTC/ETH pair and the exchange default recent window. Close-position requests are single-ID only; always refresh and verify the resulting position state.',
              'سجل الأوامر محدود بزوج BTC/ETH المختار وبالفترة الحديثة الافتراضية للمنصة. إغلاق المراكز يتم بمعرّف واحد فقط؛ حدّث البيانات وتحقق من حالة المركز بعد الطلب.',
            ),
            style: const TextStyle(fontSize: 11, color: AppColors.muted),
          ),
        ],
      ),
    );
  }
}
).hasMatch(id)) {
      setState(() => _error = _t('Enter a numeric position ID from the positions list.', 'أدخل معرّف مركز رقمي من قائمة المراكز.'));
      return;
    }
    if (!await _confirm(
      _t('Close this demo position?', 'إغلاق هذا المركز التجريبي؟'),
      _t('Only position ID $id will be submitted for market close on BingX VST. This cannot be undone.', 'سيتم إرسال طلب إغلاق سوق للمركز ذي المعرّف $id فقط على BingX VST. لا يمكن التراجع عن ذلك.'),
    )) return;
    await _run(() async {
      final result = await _api.closePosition(
        _baseUrl.text,
        _token.text,
        positionId: id,
      );
      if (mounted) setState(() => _lastAction = result);
      await _refreshAfterAction();
    });
  }

  Future<void> _lookupOrder() => _run(() async {
        final id = _orderId.text.trim();
        if (id.isEmpty) throw const VstApiException('Enter an order ID');
        final result = await _api.orderStatus(
          _baseUrl.text,
          _token.text,
          symbol: _lookupSymbol,
          orderId: id,
        );
        if (mounted) setState(() => _order = result);
      });

  Widget _section(String title, Widget child) => Card(
        color: AppColors.card,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: const TextStyle(fontWeight: FontWeight.w800)),
              const SizedBox(height: 10),
              child,
            ],
          ),
        ),
      );

  Widget _json(Map<String, dynamic>? value) {
    if (value == null) {
      return Text(_t('Not loaded', 'لم يتم الجلب بعد'),
          style: const TextStyle(color: AppColors.muted));
    }
    return SelectableText(
      const JsonEncoder.withIndent('  ').convert(value),
      style: const TextStyle(fontSize: 11, height: 1.35),
    );
  }

  @override
  Widget build(BuildContext context) {
    final enabled = _status?['enabled'] == true;
    return Scaffold(
      appBar: AppBar(
        title: Text(_t('BingX VST Demo', 'تجريبي BingX VST')),
        actions: [
          IconButton(
            onPressed: _busy ? null : _refresh,
            icon: const Icon(Icons.refresh),
            tooltip: _t('Refresh', 'تحديث'),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 28),
        children: [
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: AppColors.accent.withOpacity(0.10),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: AppColors.accent.withOpacity(0.35)),
            ),
            child: Text(
              _t(
                'DEMO ONLY · Virtual funds · No live trading endpoint exists in this app.',
                'تجريبي فقط · أموال افتراضية · لا يوجد في التطبيق اتصال تداول حقيقي.',
              ),
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12),
            ),
          ),
          const SizedBox(height: 10),
          _section(
            _t('Backend connection', 'اتصال الخادم'),
            Column(
              children: [
                TextField(
                  controller: _baseUrl,
                  keyboardType: TextInputType.url,
                  decoration: InputDecoration(
                    labelText: _t('Backend URL', 'رابط الخادم'),
                    hintText: 'http://192.168.1.10:8000',
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _token,
                  obscureText: !_tokenVisible,
                  onChanged: (_) => setState(() {}),
                  decoration: InputDecoration(
                    labelText: _t('VST backend access token', 'رمز الوصول لخادم VST'),
                    helperText: _t('Memory only: not saved on this device.', 'يبقى بالذاكرة فقط ولا يُحفظ على الهاتف.'),
                    suffixIcon: IconButton(
                      onPressed: () => setState(() => _tokenVisible = !_tokenVisible),
                      icon: Icon(_tokenVisible ? Icons.visibility_off : Icons.visibility),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: _busy ? null : _refresh,
                    icon: const Icon(Icons.link),
                    label: Text(_t('Connect and load demo account', 'اتصال وجلب الحساب التجريبي')),
                  ),
                ),
              ],
            ),
          ),
          if (_busy) const LinearProgressIndicator(),
          if (_error != null)
            Card(
              color: AppColors.bear.withOpacity(0.12),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Text(_error!, style: const TextStyle(color: AppColors.bear)),
              ),
            ),
          _section(
            _t('Demo API status', 'حالة واجهة التداول التجريبي'),
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(enabled ? Icons.check_circle : Icons.info_outline,
                        color: enabled ? AppColors.bull : AppColors.muted),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(enabled
                          ? _t('VST enabled on backend', 'VST مفعّل على الخادم')
                          : _t('Not enabled / not configured', 'غير مفعّل أو غير مُعدّ')),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                _json(_status),
              ],
            ),
          ),
          _section(_t('Account balance', 'رصيد الحساب'), _json(_balance)),
          _section(_t('Open positions', 'المراكز المفتوحة'), _json(_positions)),
          _section(
            _t('Claim virtual funds', 'طلب رصيد افتراضي'),
            Column(
              children: [
                TextField(
                  controller: _claimAmount,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: _t('Amount (1,000–100,000 VST)', 'المبلغ (١٠٠٠–١٠٠٠٠٠ VST)'),
                  ),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: OutlinedButton(
                    onPressed: _busy || !enabled || _token.text.trim().isEmpty ? null : _claim,
                    child: Text(_t('Request demo funds', 'طلب رصيد تجريبي')),
                  ),
                ),
              ],
            ),
          ),
          _section(
            _t('Place demo market order', 'تنفيذ أمر سوق تجريبي'),
            Column(
              children: [
                DropdownButtonFormField<String>(
                  value: _symbol,
                  decoration: InputDecoration(labelText: _t('Symbol', 'الزوج')),
                  items: const [
                    DropdownMenuItem(value: 'BTC-USDT', child: Text('BTC-USDT')),
                    DropdownMenuItem(value: 'ETH-USDT', child: Text('ETH-USDT')),
                  ],
                  onChanged: (v) => setState(() => _symbol = v ?? 'BTC-USDT'),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  value: _side,
                  decoration: InputDecoration(labelText: _t('Side', 'الاتجاه')),
                  items: const [
                    DropdownMenuItem(value: 'BUY', child: Text('BUY')),
                    DropdownMenuItem(value: 'SELL', child: Text('SELL')),
                  ],
                  onChanged: (v) => setState(() => _side = v ?? 'BUY'),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _quantity,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(labelText: _t('Quantity', 'الكمية')),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _busy || !enabled || _token.text.trim().isEmpty ? null : _placeOrder,
                    child: Text(_t('Place VST demo order', 'تنفيذ أمر VST تجريبي')),
                  ),
                ),
                Text(
                  _t('Backend hard limit: 25 USDT notional per order. Market orders only.', 'حد الخادم: قيمة 25 USDT كحد أقصى لكل أمر. أوامر سوق فقط.'),
                  style: const TextStyle(fontSize: 11, color: AppColors.muted),
                ),
              ],
            ),
          ),
          _section(
            _t('Check order status', 'التحقق من حالة الأمر'),
            Column(
              children: [
                TextField(
                  controller: _orderId,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(labelText: _t('Order ID', 'معرّف الأمر')),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  value: _lookupSymbol,
                  decoration: InputDecoration(labelText: _t('Order symbol', 'زوج الأمر')),
                  items: const [
                    DropdownMenuItem(value: 'BTC-USDT', child: Text('BTC-USDT')),
                    DropdownMenuItem(value: 'ETH-USDT', child: Text('ETH-USDT')),
                  ],
                  onChanged: (v) => setState(() => _lookupSymbol = v ?? 'BTC-USDT'),
                ),
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: _busy || _token.text.trim().isEmpty ? null : _lookupOrder,
                  child: Text(_t('Query order', 'استعلام عن الأمر')),
                ),
                _json(_order),
              ],
            ),
          ),
          if (_lastAction != null)
            _section(_t('Last action response', 'نتيجة آخر عملية'), _json(_lastAction)),
          const SizedBox(height: 8),
          Text(
            _t(
              'Order history is scoped to the selected BTC/ETH pair and the exchange recent-history window. Close requests target one numeric position ID only. Verify the position list after every close request.',
              'سجل الأوامر محصور بزوج BTC/ETH المختار وبالفترة الحديثة لدى المنصة. طلب الإغلاق يستهدف معرّف مركز رقمي واحداً فقط. تحقق من قائمة المراكز بعد كل طلب إغلاق.',
            ),
            style: const TextStyle(fontSize: 11, color: AppColors.muted),
          ),
        ],
      ),
    );
  }
}

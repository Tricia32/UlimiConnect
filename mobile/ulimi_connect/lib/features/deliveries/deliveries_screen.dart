import 'package:flutter/foundation.dart';
import 'package:latlong2/latlong.dart';
import '../../core/theme.dart';
import '../marketplace/market_screen.dart';
import 'delivery_map.dart';
import 'trip_route.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';
import '../../core/farmer_app_controller.dart';

class DriverDeliveriesScreen extends StatelessWidget {
  const DriverDeliveriesScreen({super.key});
  @override
  Widget build(BuildContext context) => DeliveriesScreen(
      driver: true,
      onSignOut: () => context.read<FarmerAppController>().signOut());
}

class DeliveriesScreen extends StatefulWidget {
  const DeliveriesScreen({super.key, this.driver = false, this.onSignOut});
  final bool driver;
  final VoidCallback? onSignOut;
  @override
  State<DeliveriesScreen> createState() => _DeliveriesScreenState();
}

class _DeliveriesScreenState extends State<DeliveriesScreen> {
  List<Map<String, dynamic>> items = [];
  bool loading = true;
  String? error;
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final r = await context
          .read<FarmerAppController>()
          .api
          .get('/api/v1/deliveries/');
      if (!r.ok) throw Exception();
      if (mounted)
        setState(() {
          preview = false;
          items = r.list.whereType<Map<String, dynamic>>().toList();
          selected = items.indexWhere((row) =>
              deliveryPoint(row, 'pickup') != null ||
              deliveryPoint(row, 'destination') != null);
          if (selected < 0) selected = 0;
          loading = false;
        });
    } catch (_) {
      if (mounted)
        setState(() {
          error = 'Could not load deliveries. Check your connection.';
          loading = false;
        });
    }
  }

  final scroll = ScrollController();

  @override
  void dispose() {
    scroll.dispose();
    super.dispose();
  }

  int selected = 0;
  bool hideExamples = false;
  bool preview = false;

  Future<void> request() async {
    final saved = await Navigator.push<Map<String, dynamic>>(
        context,
        MaterialPageRoute(
            builder: (_) => TransportRequestScreen(previous: items.firstOrNull)));
    if (saved != null && mounted) {
      setState(() {
        preview = false;
        items.insert(0, saved);
        selected = 0;
        error = null;
      });
      if (scroll.hasClients) scroll.jumpTo(0);
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Transport requested')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final demo = kDebugMode &&
        !widget.driver &&
        ((items.isEmpty && !hideExamples) || preview);
    final trips = demo ? sampleTrips : items;
    final current = trips.isEmpty ? null : trips[selected];
    final pickup = current == null ? null : deliveryPoint(current, 'pickup');
    final drop = current == null ? null : deliveryPoint(current, 'destination');
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.driver ? 'Assigned deliveries' : 'Deliveries'),
        actions: [
          if (kDebugMode && !widget.driver && items.isNotEmpty && !demo)
            TextButton(
              onPressed: () => setState(() {
                preview = true;
                selected = 0;
              }),
              child: const Text('Demo', style: TextStyle(color: Colors.white)),
            ),
          if (widget.onSignOut != null)
            IconButton(
                tooltip: 'Sign out',
                onPressed: widget.onSignOut,
                icon: const Icon(Icons.logout)),
        ],
      ),
      body: loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: load,
              child: ListView(
                controller: scroll,
                physics: const AlwaysScrollableScrollPhysics(),
                padding:
                    EdgeInsets.fromLTRB(16, 12, 16, widget.driver ? 48 : 140),
                children: [
                  if (widget.driver)
                    FilledButton.icon(
                      onPressed: () async {
                        await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => const MarketScreen(board: Board.driver)));
                        if (mounted) await load();
                      },
                      icon: const Icon(Icons.local_shipping_outlined),
                      label: const Text('Find loads and quote'),
                    ),
                  if (!widget.driver) ...[
                    FilledButton.icon(
                        onPressed: request,
                        icon: const Icon(Icons.add),
                        label: const Text('Request transport')),
                    const SizedBox(height: 10),
                  ],
                  if (error != null) ...[
                    Text(error!),
                    TextButton(onPressed: load, child: const Text('Retry')),
                  ],
                  if (demo)
                    Row(children: [
                      const Icon(Icons.visibility_outlined,
                          color: AgroColors.primary, size: 19),
                      const SizedBox(width: 8),
                      const Expanded(
                          child: Text('Sample deliveries',
                              style: TextStyle(fontWeight: FontWeight.bold))),
                      TextButton(
                          onPressed: () => setState(() {
                                preview = false;
                                hideExamples = true;
                                selected = 0;
                              }),
                          child: const Text('Hide demo')),
                    ]),
                  if (current != null &&
                      (pickup != null ||
                          drop != null ||
                          moving(current['status'])))
                    TripRoute(
                        key: ValueKey(current['id'] ?? selected),
                        trip: current,
                        sample: demo,
                        driver: widget.driver),
                  if (trips.isEmpty && error == null)
                    const Padding(
                        padding: EdgeInsets.all(24),
                        child: Text('No deliveries yet.',
                            textAlign: TextAlign.center)),
                  if (kDebugMode &&
                      !widget.driver &&
                      items.isEmpty &&
                      hideExamples)
                    TextButton(
                        onPressed: () => setState(() => hideExamples = false),
                        child: const Text('Show sample deliveries')),
                  for (var index = 0; index < trips.length; index++)
                    _trip(trips[index], index, demo),
                  const Padding(
                      padding: EdgeInsets.only(top: 12),
                      child: Text(
                        'Transport is coordinated manually. A request does not guarantee a vehicle or cold storage.',
                        style: TextStyle(
                            fontSize: 13, color: AgroColors.textSecondary),
                      )),
                ],
              ),
            ),
    );
  }

  Widget _trip(Map<String, dynamic> item, int index, bool demo) {
    final mapped = deliveryPoint(item, 'pickup') != null ||
        deliveryPoint(item, 'destination') != null ||
        moving(item['status']);
    final active = mapped && selected == index;
    final status =
        (item['status'] ?? '').toString().replaceAll('_', ' ').toLowerCase();
    void focus() {
      setState(() => selected = index);
      if (scroll.hasClients) {
        scroll.animateTo(0,
            duration: const Duration(milliseconds: 260), curve: Curves.easeOut);
      }
    }

    return Card(
      elevation: 0,
      color: active ? AgroColors.primaryLight : Colors.white,
      margin: const EdgeInsets.only(bottom: 8),
      shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: BorderSide(
              color: active ? AgroColors.primary : AgroColors.cardBorder)),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 12),
        leading: !demo && mapped
            ? IconButton(
                tooltip: 'Show on map',
                icon: const Icon(Icons.map_outlined),
                onPressed: focus,
              )
            : Icon(
                active ? Icons.local_shipping : Icons.local_shipping_outlined,
                color: AgroColors.primary),
        title: Text("${item['produce']} · ${item['quantity']} ${item['unit']}",
            style: const TextStyle(fontWeight: FontWeight.bold)),
        subtitle: Text(
            "${item['pickup']} → ${item['destination']}\n${status.isEmpty ? '' : status[0].toUpperCase() + status.substring(1)}"),
        isThreeLine: true,
        trailing: Icon(
            demo
                ? (active ? Icons.check_circle : Icons.map_outlined)
                : Icons.chevron_right,
            color: AgroColors.primary),
        onTap: demo
            ? focus
            : () async {
                await Navigator.push<void>(
                    context,
                    MaterialPageRoute(
                        builder: (_) => _DetailScreen(
                            id: item['id'].toString(), driver: widget.driver)));
                if (mounted) await load();
              },
      ),
    );
  }
}

class TransportRequestScreen extends StatefulWidget {
  const TransportRequestScreen({this.previous});
  final Map<String, dynamic>? previous;
  @override
  State<TransportRequestScreen> createState() => _TransportRequestScreenState();
}

class _TransportRequestScreenState extends State<TransportRequestScreen> {
  final form = GlobalKey<FormState>();
  final produce = TextEditingController(),
      quantity = TextEditingController(),
      unit = TextEditingController(text: 'kg'),
      pickup = TextEditingController(),
      destination = TextEditingController(),
      buyer = TextEditingController(),
      phone = TextEditingController(),
      low = TextEditingController(),
      high = TextEditingController();
  bool cold = false, saving = false, customUnit = false;
  DateTime? preferredDate;
  LatLng? pickupPin, destinationPin;

  void reuseRoute() {
    final last = widget.previous!;
    setState(() {
      pickup.text = last['pickup'].toString();
      destination.text = last['destination'].toString();
      pickupPin = deliveryPoint(last, 'pickup');
      destinationPin = deliveryPoint(last, 'destination');
    });
  }

  bool locating = false;
  Future<void> locate() async {
    setState(() => locating = true);
    try {
      final p = await currentFix();
      if (mounted) setState(() => pickupPin = LatLng(p.latitude, p.longitude));
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content: Text(
                'Could not get GPS. Enter a pickup location or use the map.')));
    } finally {
      if (mounted) setState(() => locating = false);
    }
  }

  Widget pinButton(bool start) {
    final point = start ? pickupPin : destinationPin;
    final name = start ? 'pickup' : 'destination';
    void update(LatLng? pin) => setState(() {
          if (start) {
            pickupPin = pin;
          } else {
            destinationPin = pin;
          }
        });
    return Row(children: [
      if (start)
        IconButton(
            tooltip: 'Use my location',
            onPressed: locating ? null : locate,
            icon: locating
                ? const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.my_location)),
      Flexible(
          child: TextButton.icon(
        icon: Icon(point == null
            ? Icons.add_location_alt_outlined
            : Icons.location_on),
        label: Text(
            point == null ? 'Pin $name on map (optional)' : 'Edit $name pin'),
        onPressed: () async {
          final value = await Navigator.push<LatLng>(
              context,
              MaterialPageRoute(
                builder: (_) => PinPicker(pickup: start, initial: point),
              ));
          if (mounted && value != null) update(value);
        },
      )),
      if (point != null)
        IconButton(
            tooltip: 'Remove $name pin',
            onPressed: () => update(null),
            icon: const Icon(Icons.close)),
    ]);
  }

  @override
  void dispose() {
    for (final c in [
      produce,
      quantity,
      unit,
      pickup,
      destination,
      buyer,
      phone,
      low,
      high
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Widget field(TextEditingController c, String label,
          {bool required = false, TextInputType? keyboard}) =>
      Padding(
          padding: const EdgeInsets.only(bottom: 14),
          child: TextFormField(
              controller: c,
              keyboardType: keyboard,
              textInputAction: TextInputAction.next,
              decoration: InputDecoration(
                  labelText: label, border: const OutlineInputBorder()),
              validator: (v) => required && (v == null || v.trim().isEmpty)
                  ? 'Required'
                  : null));
  Future<void> submit() async {
    if (saving || !form.currentState!.validate()) return;
    FocusScope.of(context).unfocus();
    if ((pickup.text.trim().isEmpty && pickupPin == null) ||
        (destination.text.trim().isEmpty && destinationPin == null)) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text('Enter or pin both pickup and destination.')));
      return;
    }
    final amount = double.tryParse(quantity.text.trim());
    final minTemp = double.tryParse(low.text.trim());
    final maxTemp = double.tryParse(high.text.trim());
    if (amount == null ||
        amount <= 0 ||
        (cold &&
            ((low.text.trim().isNotEmpty || high.text.trim().isNotEmpty) &&
                (minTemp == null || maxTemp == null || minTemp > maxTemp)))) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text(
              'Enter a positive quantity and a valid temperature range.')));
      return;
    }
    setState(() => saving = true);
    try {
      final r = await context
          .read<FarmerAppController>()
          .api
          .post('/api/v1/deliveries/', body: {
        'produce': produce.text.trim(),
        'quantity': quantity.text.trim(),
        'unit': unit.text.trim(),
        'pickup':
            pickup.text.trim().isEmpty ? 'Pickup pin' : pickup.text.trim(),
        'destination': destination.text.trim().isEmpty
            ? 'Destination pin'
            : destination.text.trim(),
        if (pickupPin != null) ...{
          'pickup_lat': pickupPin!.latitude.toStringAsFixed(6),
          'pickup_lng': pickupPin!.longitude.toStringAsFixed(6),
        },
        if (destinationPin != null) ...{
          'destination_lat': destinationPin!.latitude.toStringAsFixed(6),
          'destination_lng': destinationPin!.longitude.toStringAsFixed(6),
        },
        'buyer_name': buyer.text.trim(),
        'buyer_phone': phone.text.trim(),
        'cold_chain_required': cold,
        if (preferredDate != null)
          'preferred_date':
              '${preferredDate!.year.toString().padLeft(4, '0')}-${preferredDate!.month.toString().padLeft(2, '0')}-${preferredDate!.day.toString().padLeft(2, '0')}',
        if (cold && low.text.trim().isNotEmpty)
          'min_temperature': low.text.trim(),
        if (cold && high.text.trim().isNotEmpty)
          'max_temperature': high.text.trim(),
      });
      if (!r.ok) throw Exception();
      if (mounted) Navigator.pop(context, r.map);
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content:
                Text('Could not submit. Check your entries and connection.')));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: const Text('Request transport')),
      body: Form(
          key: form,
          child: SingleChildScrollView(
              keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
              padding: const EdgeInsets.all(16),
              child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Text(
                        'Type a location or drop a pin. Pin both ends for road directions.'),
                    const SizedBox(height: 16),
                    if (widget.previous != null)
                      TextButton.icon(
                          onPressed: reuseRoute,
                          icon: const Icon(Icons.history),
                          label: const Text('Use last pickup and destination')),
                    field(produce, 'Produce', required: true),
                    Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                              child: field(quantity, 'Quantity',
                                  required: true,
                                  keyboard:
                                      const TextInputType.numberWithOptions(
                                          decimal: true))),
                          const SizedBox(width: 12),
                          Expanded(
                              child: DropdownButtonFormField<String>(
                            initialValue: 'kg',
                            decoration: const InputDecoration(
                                labelText: 'Unit',
                                border: OutlineInputBorder()),
                            items: [
                              for (final v in [
                                'kg',
                                'bags',
                                'crates',
                                'tonnes',
                                'boxes',
                                'litres',
                                'Other'
                              ])
                                DropdownMenuItem(value: v, child: Text(v))
                            ],
                            onChanged: (value) => setState(() {
                              customUnit = value == 'Other';
                              unit.text = customUnit ? '' : value!;
                            }),
                          )),
                        ]),
                    if (customUnit) field(unit, 'Unit name', required: true),
                    field(
                        pickup,
                        pickupPin == null
                            ? 'Pickup location'
                            : 'Pickup pinned · optional name'),
                    pinButton(true),
                    field(
                        destination,
                        destinationPin == null
                            ? 'Delivery location'
                            : 'Destination pinned · optional name'),
                    pinButton(false),
                    ExpansionTile(
                        maintainState: true,
                        tilePadding: EdgeInsets.zero,
                        title: const Text('Buyer, date & cold storage'),
                        children: [
                          field(buyer, 'Buyer name (optional)'),
                          field(phone, 'Buyer phone (optional)',
                              keyboard: TextInputType.phone),
                          ListTile(
                            contentPadding: EdgeInsets.zero,
                            title: Text(preferredDate == null
                                ? 'Preferred pickup date (optional)'
                                : 'Pickup: ${preferredDate!.day}/${preferredDate!.month}/${preferredDate!.year}'),
                            trailing: const Icon(Icons.calendar_today),
                            onTap: () async {
                              final now = DateTime.now();
                              final selected = await showDatePicker(
                                  context: context,
                                  initialDate: preferredDate ?? now,
                                  firstDate:
                                      now.subtract(const Duration(days: 1)),
                                  lastDate: DateTime(now.year + 2));
                              if (selected != null && mounted)
                                setState(() => preferredDate = selected);
                            },
                          ),
                          SwitchListTile(
                              contentPadding: EdgeInsets.zero,
                              title: const Text(
                                  'Cold transport or storage needed'),
                              value: cold,
                              onChanged: (v) => setState(() => cold = v)),
                          if (cold) ...[
                            field(low, 'Minimum temperature °C (optional)',
                                keyboard: const TextInputType.numberWithOptions(
                                    decimal: true, signed: true)),
                            field(high, 'Maximum temperature °C (optional)',
                                keyboard: const TextInputType.numberWithOptions(
                                    decimal: true, signed: true))
                          ],
                        ]),
                    const SizedBox(height: 12),
                    FilledButton(
                        onPressed: saving || locating ? null : submit,
                        child: Text(saving ? 'Submitting…' : 'Submit request')),
                  ]))));
}

class _DetailScreen extends StatefulWidget {
  const _DetailScreen({required this.id, required this.driver});
  final String id;
  final bool driver;
  @override
  State<_DetailScreen> createState() => _DetailScreenState();
}

class _DetailScreenState extends State<_DetailScreen> {
  Map<String, dynamic>? delivery;
  bool busy = false;
  String? error;
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final r = await context
          .read<FarmerAppController>()
          .api
          .get('/api/v1/deliveries/${widget.id}/');
      if (!r.ok) throw Exception();
      if (mounted)
        setState(() {
          delivery = r.map;
          error = null;
        });
    } catch (_) {
      if (mounted) setState(() => error = 'Could not load this delivery.');
    }
  }

  Future<void> advance(String next) async {
    setState(() => busy = true);
    try {
      final r = await context.read<FarmerAppController>().api.post(
          '/api/v1/deliveries/${widget.id}/status/',
          body: {'status': next});
      if (!r.ok) throw Exception();
      if (mounted) setState(() => delivery = r.map);
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Could not update the delivery.')));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> upload(String kind) async {
    final source = await showModalBottomSheet<ImageSource>(
        context: context,
        builder: (context) => SafeArea(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
              ListTile(
                  leading: const Icon(Icons.camera_alt_outlined),
                  title: const Text('Take a photo'),
                  onTap: () => Navigator.pop(context, ImageSource.camera)),
              ListTile(
                  leading: const Icon(Icons.photo_library_outlined),
                  title: const Text('Choose a photo'),
                  onTap: () => Navigator.pop(context, ImageSource.gallery)),
            ])));
    if (source == null) return;
    try {
      final photo = await ImagePicker()
          .pickImage(source: source, imageQuality: 75, maxWidth: 2000);
      if (photo == null || !mounted) return;
      setState(() => busy = true);
      final r = await context.read<FarmerAppController>().api.uploadImage(
          '/api/v1/deliveries/${widget.id}/documents/',
          filePath: photo.path,
          fields: {'kind': kind});
      if (!r.ok) throw Exception();
      await load();
      if (mounted)
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('Document uploaded.')));
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
            content: Text('Upload failed. Check the image and connection.')));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = delivery;
    final next = {
      'ASSIGNED': 'COLLECTED',
      'COLLECTED': 'IN_TRANSIT',
      'IN_TRANSIT': 'DELIVERED'
    }[d?['status']];
    return Scaffold(
        appBar: AppBar(title: const Text('Delivery details')),
        body: error != null
            ? Center(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                Text(error!),
                TextButton(onPressed: load, child: const Text('Retry'))
              ]))
            : d == null
                ? const Center(child: CircularProgressIndicator())
                : ListView(padding: const EdgeInsets.all(16), children: [
                    Text('${d['produce']} · ${d['quantity']} ${d['unit']}',
                        style: Theme.of(context).textTheme.titleLarge),
                    const SizedBox(height: 12),
                    Text(
                        'Status: ${d['status'].toString().replaceAll('_', ' ')}'),
                    Text('Pickup: ${d['pickup']}'),
                    Text('Destination: ${d['destination']}'),
                    if ((d['buyer_name'] ?? '').toString().isNotEmpty)
                      Text('Buyer: ${d['buyer_name']}'),
                    if ((d['buyer_phone'] ?? '').toString().isNotEmpty)
                      Text('Buyer phone: ${d['buyer_phone']}'),
                    if (d['preferred_date'] != null)
                      Text('Preferred pickup: ${d['preferred_date']}'),
                    if (d['transport_cost_zmw'] != null)
                      Text("Transport K${d['transport_cost_zmw']}   •   Paid by ${d['cost_payer'].toString().toLowerCase()}"),
                    if ((d['driver_name'] ?? '').toString().isNotEmpty)
                      Text('Driver: ${d['driver_name']}'),
                    if (d['cold_chain_required'] == true) ...[
                      const SizedBox(height: 12),
                      const Text('Cold transport or storage requested.'),
                      if (d['min_temperature'] != null)
                        Text(
                            'Requested range: ${d['min_temperature']}–${d['max_temperature']} °C'),
                      const Text(
                          'This does not confirm continuous temperature monitoring.')
                    ],
                    if (deliveryPoint(d, 'pickup') != null ||
                        deliveryPoint(d, 'destination') != null ||
                        moving(d['status']))
                      TripRoute(
                          key: ValueKey(d['status']),
                          trip: d,
                          driver: widget.driver),
                    if (widget.driver && moving(d['status']))
                      ShareLocation(id: widget.id),
                    if (widget.driver && next != null) ...[
                      const SizedBox(height: 16),
                      FilledButton(
                          onPressed: busy ? null : () => advance(next),
                          child: Text(
                              'Mark ${next.toLowerCase().replaceAll('_', ' ')}'))
                    ],
                    const SizedBox(height: 24),
                    Text('Documents',
                        style: Theme.of(context).textTheme.titleMedium),
                    const Text(
                        'A PRCN photo is a record only; it does not issue or verify an official receipt.'),
                    for (final doc in (d['documents'] as List<dynamic>? ?? []))
                      ListTile(
                          leading: const Icon(Icons.description_outlined),
                          title: Text(doc['kind'].toString()),
                          subtitle: Text(
                              'Uploaded ${doc['created_at'].toString().split('T').first}')),
                    const SizedBox(height: 12),
                    OutlinedButton.icon(
                        onPressed: busy ? null : () => upload('POD'),
                        icon: const Icon(Icons.add_a_photo_outlined),
                        label: const Text('Upload proof of delivery')),
                    OutlinedButton.icon(
                        onPressed: busy ? null : () => upload('PRCN'),
                        icon: const Icon(Icons.add_a_photo_outlined),
                        label: const Text('Upload PRCN')),
                    if (busy) const LinearProgressIndicator(),
                  ]));
  }
}

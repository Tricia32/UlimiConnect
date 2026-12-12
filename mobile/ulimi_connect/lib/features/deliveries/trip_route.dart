import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:geolocator/geolocator.dart';
import 'package:http/http.dart' as http;
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/farmer_app_controller.dart';
import '../../core/theme.dart';
import 'delivery_map.dart';

Future<Position> currentFix() async {
  var permission = await Geolocator.checkPermission();
  if (permission == LocationPermission.denied) {
    permission = await Geolocator.requestPermission();
  }
  if (permission != LocationPermission.whileInUse &&
      permission != LocationPermission.always) {
    throw Exception('Location permission required');
  }
  return Geolocator.getCurrentPosition(
    desiredAccuracy: LocationAccuracy.high,
    timeLimit: const Duration(seconds: 12),
  );
}

class Road {
  Road(this.points, this.metres, this.seconds);
  final List<LatLng> points;
  final double metres, seconds;

  factory Road.parse(Map<String, dynamic> data) {
    final geometry = data['geometry'] as Map<String, dynamic>;
    final coords = geometry['coordinates'] as List<dynamic>;
    final points = coords
        .cast<List<dynamic>>()
        .map((pair) =>
            LatLng((pair[1] as num).toDouble(), (pair[0] as num).toDouble()))
        .toList();
    if (points.length < 2 ||
        points.any((p) =>
            !p.latitude.isFinite ||
            !p.longitude.isFinite ||
            p.latitude.abs() > 85 ||
            p.longitude.abs() > 180)) {
      throw const FormatException('No road geometry');
    }
    return Road(points, (data['distance'] as num).toDouble(),
        (data['duration'] as num).toDouble());
  }

  // Project only nearby fixes onto the route. Preserve off-route movement.
  LatLng match(LatLng fix, double accuracy) {
    final scale = math.cos(fix.latitude * math.pi / 180);
    var limit = math.pow(math.min(accuracy, 25) / 111320, 2);
    var result = fix;
    for (var i = 1; i < points.length; i++) {
      final a = points[i - 1], b = points[i];
      final x = (a.longitude - fix.longitude) * scale,
          y = a.latitude - fix.latitude;
      final dx = (b.longitude - a.longitude) * scale,
          dy = b.latitude - a.latitude;
      final length = dx * dx + dy * dy;
      if (length == 0) continue;
      final t = (-(x * dx + y * dy) / length).clamp(0.0, 1.0);
      final distance = math.pow(x + t * dx, 2) + math.pow(y + t * dy, 2);
      if (distance < limit) {
        limit = distance;
        result = LatLng(
            a.latitude + t * dy, a.longitude + t * (b.longitude - a.longitude));
      }
    }
    return result;
  }

  static const host = String.fromEnvironment('OSRM_URL',
      defaultValue: 'https://router.project-osrm.org');
  static Future<Road> load(LatLng a, LatLng b, {required bool sample}) async {
    final pair = '${a.longitude},${a.latitude};${b.longitude},${b.latitude}';
    if (sample) {
      final data =
          jsonDecode(await rootBundle.loadString('assets/sample_roads.json'))
              as Map<String, dynamic>;
      return Road.parse(data[pair] as Map<String, dynamic>);
    }
    final uri = Uri.parse(
        '$host/route/v1/driving/$pair?overview=full&geometries=geojson&steps=false');
    final response = await http.get(uri, headers: {
      'User-Agent': 'UlimiConnect/1.0 (com.ulimiconnect.farmer)'
    }).timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) throw const FormatException();
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    final routes = data['routes'] as List<dynamic>;
    if (routes.isEmpty) throw const FormatException();
    return Road.parse(routes.first as Map<String, dynamic>);
  }
}

bool moving(Object? status) => status == 'COLLECTED' || status == 'IN_TRANSIT';

class TripRoute extends StatefulWidget {
  const TripRoute(
      {super.key,
      required this.trip,
      this.sample = false,
      this.driver = false});
  final Map<String, dynamic> trip;
  final bool sample, driver;

  @override
  State<TripRoute> createState() => _TripRouteState();
}

class _TripRouteState extends State<TripRoute> with WidgetsBindingObserver {
  late final a = deliveryPoint(widget.trip, 'pickup');
  late final b = deliveryPoint(widget.trip, 'destination');
  late final ApiClient api = context.read<FarmerAppController>().api;
  late final path = "/api/v1/deliveries/${widget.trip['id']}/location/";
  Road? road;
  LatLng? vehicle;
  DateTime? captured;
  Timer? timer;
  bool loading = false, failed = false, polling = false;
  String? message;
  int step = 0;
  double accuracy = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (widget.sample) {
      unawaited(route());
    } else if (!widget.driver && moving(widget.trip['status'])) {
      startPolling();
    }
  }

  void startPolling() {
    unawaited(poll());
    timer = Timer.periodic(const Duration(seconds: 15), (_) => poll());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (widget.sample || widget.driver || !moving(widget.trip['status']))
      return;
    timer?.cancel();
    if (state == AppLifecycleState.resumed) startPolling();
  }

  Future<void> poll() async {
    if (polling || !mounted) return;
    polling = true;
    try {
      final r = await api.get(path);
      if (!mounted) return;
      if (!r.ok) throw const FormatException();
      final fix = r.map['fix'] as Map<String, dynamic>?;
      captured = DateTime.tryParse('${fix?['captured_at']}')?.toLocal();
      final fresh = captured != null &&
          DateTime.now().difference(captured!).inSeconds < 90;
      accuracy = (fix?['accuracy'] as num?)?.toDouble() ?? 0;
      vehicle = fresh
          ? deliveryPoint(
              {'gps_lat': fix?['lat'], 'gps_lng': fix?['lng']}, 'gps')
          : null;
      if (!moving(r.map['status'])) timer?.cancel();
      message = vehicle == null
          ? 'No recent driver location'
          : 'Driver GPS · ${TimeOfDay.fromDateTime(captured!).format(context)} · ±${(fix!['accuracy'] as num).round()} m';
    } on Exception {
      vehicle = null;
      message = 'Driver location unavailable';
    } finally {
      polling = false;
      if (mounted) setState(() {});
    }
  }

  Future<void> route() async {
    if (loading || a == null || b == null) return;
    setState(() {
      loading = true;
      failed = false;
    });
    try {
      final result = await Road.load(a!, b!, sample: widget.sample);
      if (!mounted) return;
      road = result;
      if (widget.sample && moving(widget.trip['status'])) {
        step = result.points.length ~/ 3;
        vehicle = result.points[step];
        timer = Timer.periodic(const Duration(milliseconds: 700), (_) {
          if (mounted)
            setState(() {
              step = (step + 1) % result.points.length;
              vehicle = result.points[step];
            });
        });
      }
    } catch (_) {
      failed = true;
    } finally {
      if (mounted)
        setState(() {
          loading = false;
        });
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final r = road;
    final marker = r != null && vehicle != null && !widget.sample
        ? r.match(vehicle!, accuracy)
        : vehicle;
    final hasMap = a != null || b != null || vehicle != null;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (hasMap) ...[
        SizedBox(
            height: 230,
            child: ClipRRect(
                borderRadius: BorderRadius.circular(18),
                child: DeliveryMap(
                    key: ValueKey((r, vehicle != null)),
                    pickup: a,
                    destination: b,
                    road: r?.points ?? const [],
                    vehicle: marker))),
        const SizedBox(height: 10),
        Text(
            [
              if (a != null) "A  ${widget.trip['pickup']}",
              if (b != null) "B  ${widget.trip['destination']}"
            ].join('   →   '),
            style: const TextStyle(
                fontWeight: FontWeight.w700, color: AgroColors.primaryDark)),
      ],
      if (r != null)
        Text(
            '${(r.metres / 1000).toStringAsFixed(1)} km · ${(r.seconds / 60).ceil()} min estimate · OSRM'),
      if (loading) const LinearProgressIndicator(),
      if (failed)
        const Text('Road route unavailable. Check your pins or connection.'),
      if (!loading && r == null && a != null && b != null) ...[
        TextButton.icon(
            onPressed: route,
            icon: const Icon(Icons.route),
            label: Text(failed ? 'Retry route' : 'Show road route')),
        if (!widget.sample)
          Text(
              'Sends both pins to ${Uri.parse(Road.host).host} for directions.',
              style: Theme.of(context).textTheme.bodySmall),
      ],
      if (widget.sample && moving(widget.trip['status']))
        const Text('Simulated vehicle · Demo only'),
      if (message != null) Text(message!),
      if (marker != vehicle) const Text('Position matched to nearby road'),
      const SizedBox(height: 10),
    ]);
  }
}

// This control lives on the assigned driver's detail page only.
class ShareLocation extends StatefulWidget {
  const ShareLocation({super.key, required this.id});
  final String id;
  @override
  State<ShareLocation> createState() => _ShareLocationState();
}

class _ShareLocationState extends State<ShareLocation>
    with WidgetsBindingObserver {
  late final ApiClient api = context.read<FarmerAppController>().api;
  late final path = '/api/v1/deliveries/${widget.id}/location/';
  Timer? timer;
  bool sending = false;
  String? notice;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  Future<void> send() async {
    if (sending || timer == null) return;
    final session = timer;
    sending = true;
    try {
      final p = await currentFix();
      if (!mounted || timer != session) return;
      final r = await api.post(path, body: {
        'lat': p.latitude,
        'lng': p.longitude,
        'accuracy': p.accuracy,
        'captured_at': p.timestamp.toUtc().toIso8601String()
      });
      if (timer != session) {
        if (timer == null) await clear();
        return;
      }
      if (!r.ok) throw const FormatException();
      notice = 'Sharing GPS with the farmer';
    } catch (_) {
      if (timer == session) {
        stop();
        notice = 'Sharing stopped. Check GPS, permission and connection.';
      }
    } finally {
      sending = false;
      if (mounted) setState(() {});
    }
  }

  Future<void> clear() async {
    try {
      await api.post(path, body: {'stop': true});
    } on Exception {/* Server expiry also clears the fix. */}
  }

  void stop() {
    if (timer == null) return;
    timer?.cancel();
    timer = null;
    notice = null;
    unawaited(clear());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.hidden ||
        state == AppLifecycleState.detached) {
      stop();
      if (mounted) setState(() {});
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    stop();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text(
            'Share your GPS with this farmer every 15 seconds while this screen is open. Locations expire after 90 seconds.'),
        OutlinedButton.icon(
            icon: const Icon(Icons.my_location),
            label: Text(timer == null ? 'Share location' : 'Stop sharing'),
            onPressed: () {
              if (timer != null) {
                setState(stop);
                return;
              }
              setState(() {
                timer =
                    Timer.periodic(const Duration(seconds: 15), (_) => send());
                notice = 'Getting GPS…';
              });
              unawaited(send());
            }),
        if (notice != null) Text(notice!),
      ]);
}

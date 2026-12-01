export function Name() { return "AMD Radeon RX 9060 XT & Mobo Fan Controller"; }
export function VendorId() { return 0x1002; }
export function ProductId() { return 0x7590; }
export function Publisher() { return "Antigravity Native Fan Bridge"; }
export function Type() { return "Hid"; }
export function DeviceType() { return "lightingcontroller"; }
export function LacksOnBoardLeds() { return true; }
export function SupportsFanControl() { return true; }
export function ImageUrl() {
	return "https://assets.signalrgb.com/devices/brands/amd/gpus/radeon-rx.png";
}

/* global
controlMode:readonly
*/
export function ControllableParameters() {
	return [
		{
			"property": "controlMode",
			"label": "Fan Control Mode",
			"type": "combobox",
			"values": ["SignalRGB Curves / Manual", "Auto (VBIOS & BIOS SmartFan)"],
			"default": "SignalRGB Curves / Manual",
			"description": "Use SignalRGB fan curves/manual sliders or hand control back to GPU VBIOS Zero-RPM & Motherboard BIOS"
		}
	];
}

export function Validate(endpoint) {
	return endpoint.usage_page === 0xff00 || endpoint.interface === 0;
}

const FAN_GPU = "AMD RX 9060 XT Fan";
const FAN_MOBO_1 = "Motherboard Fan 1";
const FAN_MOBO_2 = "Motherboard Fan 2";
const FAN_MOBO_3 = "Motherboard Fan 3";

let lastPollMs = 0;
const POLL_INTERVAL_MS = 1000;

export function Initialize() {
	device.createFanControl(FAN_GPU);
	device.createFanControl(FAN_MOBO_1);
	device.createFanControl(FAN_MOBO_2);
	device.createFanControl(FAN_MOBO_3);
	lastPollMs = 0;
	device.log("Initialized AMD RX 9060 XT & Motherboard Fan Controller inside SignalRGB.");
}

function readTelemetry() {
	let pkt = null;
	for (let i = 0; i < 4; i++) {
		const r = device.read([0x00], 32, 30);
		if (!r || r.length < 12 || device.getLastReadSize() <= 0) break;
		pkt = r;
	}
	if (!pkt) return;

	const off = (pkt[0] === 0x01) ? 0 : (pkt[1] === 0x01 ? 1 : -1);
	if (off < 0 || pkt.length < off + 12) return;

	const gpuRpm = pkt[off + 4] | (pkt[off + 5] << 8);
	const m1Rpm = pkt[off + 6] | (pkt[off + 7] << 8);
	const m2Rpm = pkt[off + 8] | (pkt[off + 9] << 8);
	const m3Rpm = pkt[off + 10] | (pkt[off + 11] << 8);

	device.setRPM(FAN_GPU, gpuRpm);
	device.setRPM(FAN_MOBO_1, m1Rpm);
	device.setRPM(FAN_MOBO_2, m2Rpm);
	device.setRPM(FAN_MOBO_3, m3Rpm);
}

function writeTargets(gpuPct, m1Pct, m2Pct, m3Pct) {
	const pkt = [
		0x00, 0x02,
		gpuPct & 0xff,
		m1Pct & 0xff,
		m2Pct & 0xff,
		m3Pct & 0xff
	];
	while (pkt.length < 33) pkt.push(0x00);
	device.write(pkt, 33);
}

export function Render() {
	const now = Date.now();
	if (now - lastPollMs < POLL_INTERVAL_MS) return;
	lastPollMs = now;

	readTelemetry();

	if (device.fanControlDisabled() || controlMode === "Auto (VBIOS & BIOS SmartFan)") {
		writeTargets(0xff, 0xff, 0xff, 0xff);
		return;
	}

	const gpuPct = Math.round(Math.max(0, Math.min(1, device.getNormalizedFanlevel(FAN_GPU))) * 100);
	const m1Pct = Math.round(Math.max(0, Math.min(1, device.getNormalizedFanlevel(FAN_MOBO_1))) * 100);
	const m2Pct = Math.round(Math.max(0, Math.min(1, device.getNormalizedFanlevel(FAN_MOBO_2))) * 100);
	const m3Pct = Math.round(Math.max(0, Math.min(1, device.getNormalizedFanlevel(FAN_MOBO_3))) * 100);

	writeTargets(gpuPct, m1Pct, m2Pct, m3Pct);
}

export function Shutdown() {
	writeTargets(0xff, 0xff, 0xff, 0xff);
}

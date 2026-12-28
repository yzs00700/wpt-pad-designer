# -*- coding: utf-8 -*-
"""Iterate SS operating-point currents with Maxwell Litz losses and mutual inductance.

Model and limits:
- SS compensation at exact fundamental resonance. Output power and equivalent AC
  load are fixed. RX current is sqrt(Pout/RL) RMS, -90 deg relative to TX.
- With positive |M| and the page winding convention the resonant RX mesh is
  j*omega*M*I_tx + (RL + R_rx)*I_rx = 0. omega*M is in ohms and currents are
  RMS, so I_tx = I_rx*(RL + R_rx)/(omega*M) is dimensionally amperes.
- TX current is updated from Maxwell M and the RX equivalent resistance.
- Both windings are driven at these currents and phases. Pcu/Irms^2 is only the
  equivalent resistance for this pair of phasors: a screening feedback
  approximation, not an independent winding constant or an LCR meter Rs.
  Aluminum (SolidLoss) is reported in total and is not split between windings.
- A response must confirm the solve (solve_quality.converged), loss_operating_valid,
  coil_mode and the excitation actually applied. Missing Rac, copper loss or
  aluminum loss is invalid evidence, never zero.
- The response must also echo the request it answered: geometry (OD/ID/shape/
  ferrite), air gap, spacers (ins/tim, zero unless insOn/timOn is set), wire gauge
  (litzN/litzD/litzTwist/litzFill/bundleD/turnIns), turns (N) and per-turn mode
  (explicitTurns/turn_geometry). In this linked request (rxSplit False) the same
  per-side check covers both turn_geometry (TX) and turn_geometry.rx: linked
  explicit windings echo both sides, linked equivalent windings emit no
  turn_geometry.rx, and params.rx (independent RX parameters) must be absent.
  Echoed values are compared with the bridge's own rounding (Dfer/Dalu/delta to
  1 decimal, bundleD/turn_gap to 4, L/L2/M to 2, k to 4). L, L2, M must be
  positive, 0 < k < 1, and k must agree with the rounded L/L2/M within their
  rounding interval.
- eta_em is reported only after the SS current iteration converged:
  100 * target Pout / (target Pout + TX copper + RX copper + total aluminum
  SolidLoss). Core, compensation and converter losses are excluded. It is a
  screening estimate, not measured system efficiency or a standard compliance result.
"""
import json
import math
import urllib.request

URL = "http://127.0.0.1:8765/solve"
P_OUT = 3000.0
FREQ = 85000.0
RL = 18.648374510228066
CANDIDATES = [800, 1000, 1200]
MAX_ITER = 4
RAC_BASIS = ("Two-sided excitation: Pcu / Irms² at these currents and phases only. "
             "RX feedback is approximate, not an independent winding or LCR resistance.")
ETA_SCOPE = ("SS estimate: 100 * target Pout / (target Pout + TX copper + RX copper "
             "+ total SolidLoss attributed to aluminum). Excludes core, compensation "
             "and converter losses. Not measured system efficiency.")
BASE = {
    "OD": 250, "ID": 120, "N": 12, "gap": 30, "freq": FREQ,
    "tf": 3, "ta": 3, "Dfer": 300, "Dalu": 291, "ferMu": 3300,
    "shape": "circ", "tile": 100, "gapTile": 0.1, "coilH": 4,
    "aluSig": 3.55e7, "litzD": 0.1, "litzTwist": 1.05, "litzFill": 0.55,
    "turnIns": 0.2, "explicitTurns": True, "phase_tx": 0.0, "phase_rx": -90.0,
}

def solve(payload):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as r:
        return json.loads(r.read().decode("utf-8"))

def _number(value, name, *, minimum=None):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or (minimum is not None and value < minimum)):
        raise ValueError(f"missing or invalid {name}")
    return value


def _close(a, b, *, abs_tol=1e-9, rel_tol=1e-12):
    return math.isclose(a, b, abs_tol=abs_tol, rel_tol=rel_tol)


def _rounded_match(value, raw, decimals, name):
    """Accept ``value`` only when it can be ``round(raw, decimals)``.

    wpt_bridge echoes Dfer/Dalu rounded to 1 decimal, bundleD and turn_gap_mm
    to 4, and L/L2/M to 2.  A rounding step moves a printed value by at most
    half a unit in the last place, so compare against that interval instead of
    an exact float.
    """
    _number(value, name)
    if abs(value - raw) > 0.5 * 10 ** (-decimals) + 1e-9:
        raise ValueError("mismatched %s" % name)
    return value


def _expected_2d_echo(q):
    """Derive the ``params`` / ``turn_geometry`` echo wpt_bridge.build_and_solve
    returns for this linked 2D request (rxSplit False), with the bridge's own
    defaults.  Values are unrounded here; the caller applies the bridge's
    per-field rounding tolerance where the bridge rounds.
    """
    od = float(q["OD"])
    id_ = float(q.get("ID", od * 0.48))
    n = int(round(float(q.get("N", 12))))
    gap = float(q.get("gap", 30))
    tf = float(q.get("tf", 5))
    ta = float(q.get("ta", 3))
    dfer = float(q.get("Dfer") or od + 30)
    dalu = float(q.get("Dalu") or dfer * 0.97)
    fer_mu = float(q.get("ferMu", 3300))
    alu_sig = float(q.get("aluSig", 3.55e7))
    coil_h = float(q.get("coilH", 4))
    tile = float(q.get("tile") or 0)
    gapt = float(q.get("gapTile") or 0)
    shape = str(q.get("shape", "circ"))
    fer_shape = str(q.get("ferShape", "round")).lower()
    fer_on = q.get("ferOn", True)
    alu_on = q.get("aluOn", True)
    fer_eq = False
    if shape == "circ" and fer_shape == "square":
        # wpt_bridge replaces square ferrite with an equal-area round plate.
        _d = max(1.0, dfer)
        _dl = max(1.0, float(q.get("DferL") or dfer))
        dfer = round(math.sqrt(4.0 * _d * _dl / math.pi), 2)
        _a = max(1.0, dalu)
        _al = max(1.0, float(q.get("DaluL") or dalu))
        dalu = round(math.sqrt(4.0 * _a * _al / math.pi), 2)
        fer_shape = "round"
        fer_eq = True
    if not fer_on:
        tf = 0.0
    if not alu_on:
        ta = 0.0
    dx = float(q.get("dx") or 0)
    dy = float(q.get("dy") or 0)
    delta = (dx * dx + dy * dy) ** 0.5
    litz_n = max(1, int(round(float(q.get("litzN") or 400))))
    litz_d = max(0.02, float(q.get("litzD") or 0.10))
    litz_twist = max(1.0, float(q.get("litzTwist") or 1.05))
    litz_fill = min(0.80, max(0.35, float(q.get("litzFill") or 0.55)))
    turn_ins = 0.20 if q.get("turnIns") is None else float(q["turnIns"])
    copper = math.sqrt(litz_n) * litz_d
    bundle = (copper / math.sqrt(litz_fill) if q.get("bundleOD") is None
              else float(q["bundleOD"]))
    explicit = bool(q.get("explicitTurns", False))
    window = od / 2.0 - id_ / 2.0
    if explicit:
        required = n * bundle + max(n - 1, 0) * turn_ins
        turn_gap = (max(0.0, (window - n * bundle) / (n - 1)) if n > 1 else 0.0)
    else:
        required = None
        turn_gap = None
    # wpt_bridge.spacers(): ins/tim only count when the matching *On flag is set.
    ins = float(q.get("ins", 0)) if q.get("insOn", False) else 0.0
    tim = float(q.get("tim", 0)) if q.get("timOn", False) else 0.0
    return {
        "OD": od, "ID": id_, "shape": shape, "N": n, "gap": gap, "tf": tf, "ta": ta,
        "Dfer": dfer, "Dalu": dalu, "ferMu": fer_mu, "aluSig": alu_sig, "coilH": coil_h,
        "tile": tile, "gapTile": gapt, "ferShape": fer_shape,
        "ferEq": fer_eq,
        "ferMode": str(q.get("ferMode", "tiled")), "dx": dx, "dy": dy, "delta": delta,
        "litzN": litz_n, "litzD": litz_d, "litzTwist": litz_twist, "litzFill": litz_fill,
        "bundleD": bundle, "turnIns": turn_ins, "explicitTurns": explicit,
        "ferOn": fer_on, "aluOn": alu_on, "window": window,
        "required_window": required, "turn_gap": turn_gap,
        "ins": ins, "tim": tim,
    }


def _check_turn_side(tg_side, echo, label):
    """Validate one winding side's turn_geometry against the request echo.

    wpt_bridge.build_and_solve emits the same per-turn geometry for the TX entry
    and for ``turn_geometry.rx`` when the linked winding is explicit.  The same
    check is therefore applied to both sides.
    """
    if not isinstance(tg_side, dict):
        raise ValueError("missing %s" % label)
    want_mode = "explicit" if echo["explicitTurns"] else "equivalent"
    if tg_side.get("mode") != want_mode:
        raise ValueError("mismatched %s.mode" % label)
    if type(tg_side.get("turns")) is not int or tg_side.get("turns") != echo["N"]:
        raise ValueError("mismatched %s.turns" % label)
    if echo["explicitTurns"]:
        _rounded_match(_number(tg_side.get("bundle_d_mm"), label + ".bundle_d_mm"),
                       echo["bundleD"], 4, label + ".bundle_d_mm")
        _rounded_match(_number(tg_side.get("turn_gap_mm"), label + ".turn_gap_mm"),
                       echo["turn_gap"], 4, label + ".turn_gap_mm")
        if not _close(_number(tg_side.get("min_insulation_mm"), label + ".min_insulation_mm"),
                      echo["turnIns"]):
            raise ValueError("mismatched %s.min_insulation_mm" % label)
        if echo["required_window"] > echo["window"] + 1e-9:
            raise ValueError("%s exceeds the radial winding window" % label)
    else:
        for key in ("bundle_d_mm", "turn_gap_mm", "min_insulation_mm"):
            if tg_side.get(key) is not None:
                raise ValueError("unexpected %s.%s in equivalent mode" % (label, key))


def _check_evidence(r, q):
    """Check the flat 2D /solve response against this iteration's request.

    A missing Rac, copper loss or aluminum loss is invalid evidence, never zero.
    An unconfirmed solve or a response whose excitation does not match this
    request cannot be used to report a converged efficiency.
    """
    if not isinstance(r, dict) or r.get("error") or r.get("cancelled") or r.get("ok") is False:
        reason = r.get("error") if isinstance(r, dict) else None
        raise ValueError(reason or "failed or cancelled solve")
    quality = r.get("solve_quality")
    if not isinstance(quality, dict) or quality.get("error"):
        raise ValueError("missing or invalid solve_quality")
    if quality.get("converged") is not True:
        raise ValueError("solve_quality.converged not confirmed")
    if "converged" in r and r.get("converged") is not True:
        raise ValueError("top-level converged not confirmed")
    if "status" in quality and str(quality["status"]).strip().lower() != "normal completion":
        raise ValueError("inconsistent solve_quality.status")
    if "passes" in quality or "max_passes" in quality:
        passes, limit = quality.get("passes"), quality.get("max_passes")
        if type(passes) is not int or type(limit) is not int or not 0 < passes < limit:
            raise ValueError("invalid solve_quality passes or adaptive pass limit reached")
    if r.get("loss_operating_valid") is not True:
        raise ValueError("loss_operating_valid not confirmed for both windings and aluminum")
    if r.get("coil_mode") != "coil":
        raise ValueError("coil_mode is not the explicit coil winding mode")
    if r.get("eddy_effects") is not True:
        raise ValueError("eddy_effects not confirmed for aluminum")

    e, p = r.get("excitation"), r.get("params")
    if not isinstance(e, dict) or e.get("basis") != "rms_to_peak_v1":
        raise ValueError("missing or invalid excitation.basis")
    if not isinstance(p, dict):
        raise ValueError("missing params")
    for key in ("freq", "litzN"):
        if _number(p.get(key), f"params.{key}") != q[key]:
            raise ValueError(f"mismatched params.{key}")
    if p.get("aluOn") is not True or p.get("rxSplit") is not False:
        raise ValueError("expected linked coils with aluminum")
    if "rx" in p:
        raise ValueError("unexpected params.rx in linked mode")

    for side in ("tx", "rx"):
        current, phase = f"I_{side}", f"phase_{side}"
        rms = _number(e.get(current + "_rms"), current + "_rms")
        peak = _number(e.get(current + "_peak"), current + "_peak")
        if (rms <= 0 or abs(rms - q[current]) >= 1e-6
                or abs(_number(p.get(current), current) - rms) >= 1e-6
                or not math.isclose(peak, math.sqrt(2) * rms, rel_tol=1e-8)):
            raise ValueError(f"mismatched {current} RMS or peak")
        angle = _number(e.get(phase + "_deg"), phase + "_deg")
        if (abs(math.remainder(angle - q[phase], 360)) >= 1e-6
                or abs(math.remainder(_number(p.get(phase), phase) - angle, 360)) >= 1e-6):
            raise ValueError(f"mismatched {phase}")

        rac_key, loss_key = f"rac_{side}_mohm", f"stranded_loss_{side}"
        rac = _number(r.get(rac_key), rac_key)
        loss = _number(r.get(loss_key), loss_key)
        # The bridge rounds W and mΩ independently to four decimal places.
        scale = rms * rms * 1e-3
        if rac <= 0 or loss <= 0 or not math.isclose(
                loss, rac * scale, rel_tol=1e-12, abs_tol=0.00005 * (1 + scale)):
            raise ValueError(f"invalid or inconsistent {rac_key} and {loss_key}")
    _number(r.get("alu_loss_total"), "alu_loss_total", minimum=0)

    # --- the response must echo the geometry / gap / wire / turns it was asked for ---
    echo = _expected_2d_echo(q)

    def _must(key, expected):
        if not _close(_number(p.get(key), "params." + key), expected):
            raise ValueError("mismatched params.%s" % key)

    for key in ("OD", "ID", "gap", "tf", "ta", "ferMu", "aluSig", "coilH", "tile",
                "gapTile", "litzD", "litzTwist", "litzFill", "turnIns", "dx", "dy",
                "ins", "tim"):
        _must(key, echo[key])
    if p.get("shape") != echo["shape"]:
        raise ValueError("mismatched params.shape")
    if p.get("ferShape") != echo["ferShape"]:
        raise ValueError("mismatched params.ferShape")
    if p.get("ferMode") != echo["ferMode"]:
        raise ValueError("mismatched params.ferMode")
    if p.get("ferEq") is not echo["ferEq"]:
        raise ValueError("mismatched params.ferEq")
    if p.get("ferOn") is not echo["ferOn"]:
        raise ValueError("mismatched params.ferOn")
    # Dfer/Dalu and delta are rounded to one decimal by the bridge.
    _rounded_match(_number(p.get("Dfer"), "params.Dfer"), echo["Dfer"], 1, "params.Dfer")
    _rounded_match(_number(p.get("Dalu"), "params.Dalu"), echo["Dalu"], 1, "params.Dalu")
    _rounded_match(_number(p.get("delta"), "params.delta"), echo["delta"], 1, "params.delta")
    # N, litzN and explicitTurns are echoed as an int / bool, never coerced.
    if type(p.get("N")) is not int or p.get("N") != echo["N"]:
        raise ValueError("mismatched params.N")
    if type(p.get("litzN")) is not int or p.get("litzN") != echo["litzN"]:
        raise ValueError("mismatched params.litzN")
    if p.get("explicitTurns") is not echo["explicitTurns"]:
        raise ValueError("mismatched params.explicitTurns")
    _rounded_match(_number(p.get("bundleD"), "params.bundleD"), echo["bundleD"], 4,
                   "params.bundleD")

    # --- turn_geometry must describe the same winding the request asked for ---
    tg = r.get("turn_geometry")
    if not isinstance(tg, dict):
        raise ValueError("missing turn_geometry")
    _check_turn_side(tg, echo, "turn_geometry")
    # Linked request: wpt_bridge echoes turn_geometry.rx for explicit windings
    # (same winding as TX) and emits no turn_geometry.rx for equivalent windings.
    rx_tg = tg.get("rx")
    if echo["explicitTurns"]:
        if rx_tg is None:
            raise ValueError("missing turn_geometry.rx for linked explicit windings")
        _check_turn_side(rx_tg, echo, "turn_geometry.rx")
    elif rx_tg is not None:
        raise ValueError("unexpected turn_geometry.rx for linked equivalent windings")

    # --- inductance / coupling: physical constraints + rounding consistency ---
    L = _number(r.get("L"), "L")
    L2 = _number(r.get("L2"), "L2")
    M = _number(r.get("M"), "M")
    k = _number(r.get("k"), "k")
    if L <= 0 or L2 <= 0 or M <= 0:
        raise ValueError("L, L2 and M must be positive µH")
    if not 0.0 < k < 1.0:
        raise ValueError("k must satisfy 0 < k < 1")
    half = 0.005  # L, L2 and M are rounded to two decimals by the bridge
    lo = max(M - half, 0.0) / math.sqrt((L + half) * (L2 + half))
    hi = (M + half) / math.sqrt(max(L - half, 1e-12) * max(L2 - half, 1e-12))
    if not (lo - 0.00005 <= k <= hi + 0.00005):
        raise ValueError("k is inconsistent with rounded L, L2 and M")


def run_candidate(strands):
    omega = 2.0 * math.pi * FREQ
    i_rx = math.sqrt(P_OUT / RL)
    m_h = 40.16e-6
    r_rx_eq = 0.03
    history = []
    result = {"strands": strands, "iterations": history, "final": None, "converged": False,
              "Rac_basis": RAC_BASIS, "eta_em_scope": ETA_SCOPE}
    for iteration in range(1, MAX_ITER + 1):
        i_tx = i_rx * (RL + r_rx_eq) / (omega * m_h)
        q = dict(BASE, freq=FREQ, litzN=strands, I_tx=i_tx, I_rx=i_rx)
        try:
            if not math.isfinite(i_tx) or i_tx <= 0:
                raise ValueError("invalid SS TX current")
            r = solve(q)
            _check_evidence(r, q)
            p_cu = r["stranded_loss_tx"] + r["stranded_loss_rx"]
            p_alu = r["alu_loss_total"]
            denominator = _number(P_OUT + p_cu + p_alu, "efficiency denominator")
        except (ValueError, OverflowError) as exc:
            return dict(result, status="invalid_evidence", failed_iteration=iteration, error=str(exc))
        except OSError as exc:
            return dict(result, status="solver_error", failed_iteration=iteration, error=str(exc))
        m_new = r["M"] * 1e-6
        r_rx_new = r["rac_rx_mohm"] * 1e-3
        m_change = abs(m_new - m_h) / m_new
        r_change = abs(r_rx_new - r_rx_eq) / max(r_rx_new, 1e-9)
        converged = m_change < 0.002 and r_change < 0.01
        geometry = r.get("turn_geometry") or {}
        history.append({
            "iteration": iteration, "I_tx_rms_A": round(i_tx, 6), "I_rx_rms_A": round(i_rx, 6),
            "solve_quality": r["solve_quality"], "excitation": r["excitation"],
            "M_relative_change": m_change, "Rac_rx_relative_change": r_change,
            "converged": converged,
            "M_uH": r.get("M"), "L_uH": r.get("L"), "k": r.get("k"),
            "Rac_tx_mohm": r.get("rac_tx_mohm"), "Rac_rx_mohm": r.get("rac_rx_mohm"),
            "Pcu_tx_W": r.get("stranded_loss_tx"), "Pcu_rx_W": r.get("stranded_loss_rx"),
            "Palu_total_W": r.get("alu_loss_total"),
            "Pcu_total_W": round(p_cu, 6), "Palu_total_W_normalized": round(p_alu, 6),
            "eta_em_denominator_W": round(denominator, 6) if converged else None,
            "eta_em_percent": round(100.0 * P_OUT / denominator, 6) if converged else None,
            "bundle_d_mm": geometry.get("bundle_d_mm"),
            "turn_gap_mm": geometry.get("turn_gap_mm"), "seconds": r.get("seconds"),
        })
        if converged:
            return dict(result, status="converged", converged=True, final=history[-1])
        m_h, r_rx_eq = m_new, r_rx_new
    return dict(result, status="iteration_limit", error=f"SS did not converge in {MAX_ITER} iterations")

def main():
    results = []
    for n in CANDIDATES:
        try:
            item = run_candidate(n)
            final = item["final"]
            if final is None:
                print(n, item["status"], item["error"])
            else:
                print(n, final["I_tx_rms_A"], final["Pcu_total_W"], final["Palu_total_W"], final["eta_em_percent"])
            results.append(item)
        except Exception as e:
            results.append({"strands": n, "status": "error", "converged": False, "final": None,
                            "error": "%s: %s" % (type(e).__name__, e)})
            print(n, results[-1]["error"])
    with open("validation_workpoint_iterated.json", "w", encoding="utf-8") as f:
        json.dump({"Pout_W": P_OUT, "RL_ohm": RL, "frequency_Hz": FREQ, "results": results},
                  f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()

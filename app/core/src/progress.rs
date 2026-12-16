//! One bar for a whole make (docs/decisions.md D30, change 4). Each step has one weight: its share of the time real
//! makes took on the M5 Max, read from the file times of the fifteen kept makes of 2026-12-13 to 2026-12-16 (about 5
//! minutes to draw, 30 to build, 12 to take the light out, 2 for everything after). It is no promise of time, only how
//! far along the make is.
//!
//! Only steps that really run count: one the settings turn off is never in the bar, and one whose result is reused from
//! an earlier version leaves it as soon as make-asset says so. The bar never goes back: a second drawing after a flawed
//! one, or a step that starts its own count again, leaves it where it was until the make is past that point.

/// Minutes a step takes, about. Unknown steps count a little.
fn weight(step: &str) -> f64 {
    match step {
        AGENT => 1.0,
        "concept" => 5.0,
        "generate" => 30.0,
        "delight" => 12.0,
        "reduce" => 1.5,
        "source" | "unspill" | "match" | "parts" | "unwrap" | "bake" => 0.3,
        _ => 0.1,
    }
}

const AGENT: &str = "note";
/// What is left of the delight step when its light estimate is reused.
const FINISH_LIGHT: f64 = 0.3;

#[derive(Debug, Clone, PartialEq)]
struct Part {
    step: String,
    weight: f64,
    /// 0 to 1.
    done: f64,
    started: bool,
}

#[derive(Debug, Clone, Default, PartialEq)]
pub struct Bar {
    parts: Vec<Part>,
    now: Option<usize>,
    shown: f64,
    /// Lines of the light estimate seen: it prints one after each of its four passes.
    passes: u32,
}

impl Bar {
    /// `steps`: the steps these settings run, in order. `note`: an agent reads a note first.
    pub fn new(steps: &[String], note: bool) -> Bar {
        let part = |s: &str| Part {
            step: s.to_string(),
            weight: weight(s),
            done: 0.0,
            started: false,
        };
        Bar {
            parts: note
                .then(|| part(AGENT))
                .into_iter()
                .chain(steps.iter().map(|s| part(s)))
                .collect(),
            ..Default::default()
        }
    }

    /// The note was read and the steps are known now (the agent may have turned one on or off).
    pub fn run(&mut self, steps: &[String], note: bool) {
        let shown = self.value();
        *self = Bar::new(steps, note);
        self.shown = shown;
        if note {
            self.parts[0].done = 1.0;
            self.parts[0].started = true;
        }
    }

    /// A step started: those before it are over. One before it that never started did not run, so it does not count.
    pub fn step(&mut self, step: &str) {
        let Some(i) = self.parts.iter().position(|p| p.step == step) else {
            return;
        };
        if self.now.is_some_and(|n| i <= n) {
            return;
        }
        for p in &mut self.parts[..i] {
            if p.started {
                p.done = 1.0;
            } else {
                p.weight = 0.0;
            }
        }
        self.parts[i].started = true;
        self.now = Some(i);
    }

    /// The running step's own progress, 0 to 1.
    pub fn detail(&mut self, step: &str, done: f64) {
        if let Some(p) = self.now.and_then(|i| self.parts.get_mut(i))
            && p.step == step
            && done.is_finite()
        {
            p.done = p.done.max(done.clamp(0.0, 1.0));
        }
    }

    /// What make-asset's other lines say: a reused step, and how far the light estimate is.
    pub fn line(&mut self, line: &str) {
        for s in ["concept", "generate"] {
            if line.starts_with(&format!("{s}: reused from "))
                && let Some(p) = self.parts.iter_mut().find(|p| p.step == s)
            {
                p.weight = 0.0;
            }
        }
        if (line.starts_with("delight: light estimate reused")
            || line.starts_with("light already estimated for this paint"))
            && let Some(p) = self.parts.iter_mut().find(|p| p.step == "delight")
        {
            p.weight = FINISH_LIGHT;
        }
        let light = self.now.is_some_and(|i| {
            self.parts[i].step == "delight" && self.parts[i].weight > FINISH_LIGHT
        });
        if light && (line.starts_with("texels ") || line.starts_with("{\"net\"")) {
            self.passes += 1;
            self.detail("delight", f64::from(self.passes.min(4)) * 0.24);
        }
    }

    /// 0 to 1, never less than it was.
    pub fn value(&mut self) -> f64 {
        let all: f64 = self.parts.iter().map(|p| p.weight).sum();
        let done: f64 = self.parts.iter().map(|p| p.weight * p.done).sum();
        if all > 0.0 {
            self.shown = self.shown.max(done / all);
        }
        self.shown
    }

    /// It really draws or builds in 3D: those makes took up to two hours and twenty minutes, the others minutes.
    pub fn long(&self) -> bool {
        self.parts
            .iter()
            .any(|p| p.started && (p.step == "concept" || p.step == "generate"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn steps(s: &str) -> Vec<String> {
        s.split(' ').map(str::to_string).collect()
    }
    const ALL: &str = "concept generate source delight match reduce unwrap bake inspect master sbox unreal roblox";

    /// Play (what, value) and return the bar after each, checking it never goes back.
    fn play(b: &mut Bar, events: &[(&str, f64)]) -> Vec<f64> {
        let mut last = b.value();
        events
            .iter()
            .map(|(e, d)| {
                match e.split_once(' ') {
                    Some(("step", s)) => b.step(s),
                    Some(("at", s)) => b.detail(s, *d),
                    _ => b.line(e),
                }
                let v = b.value();
                assert!(v >= last && v <= 1.0, "{e}: {last} then {v}");
                last = v;
                v
            })
            .collect()
    }

    #[test]
    fn a_whole_make_moves_forward_and_building_is_most_of_it() {
        let mut b = Bar::new(&steps(ALL), false);
        let v = play(
            &mut b,
            &[
                ("step concept", 0.0),
                ("at concept", 0.9),
                ("at concept", 0.1), // a second sheet after a flawed one
                ("step generate", 0.0),
                ("at generate", 0.5),
                ("at generate", 0.0),
                ("step source", 0.0),
                ("step delight", 0.0),
                ("texels 2330065 seconds 163.5", 0.0),
                ("{\"net\": \"lighting\"}", 0.0),
                ("step match", 0.0),
                ("step reduce", 0.0),
                ("step bake", 0.0),
                ("step roblox", 0.0),
            ],
        );
        assert_eq!(v[1], v[2], "the second sheet does not move it back");
        assert!(v[6] - v[3] > 0.5, "{v:?}");
        assert!(v[8] < v[9] && v[13] > 0.98 && v[13] < 1.0, "{v:?}");
        assert!(b.long());
    }

    #[test]
    fn reused_and_skipped_steps_do_not_count() {
        // everything reused: the bar starts at nothing and the cut is most of what is left
        let mut b = Bar::new(&steps(ALL), false);
        let v = play(
            &mut b,
            &[
                ("concept: reused from Version 7", 0.0),
                ("generate: reused from Version 7", 0.0),
                ("step source", 0.0),
                ("delight: light estimate reused from Version 7", 0.0),
                ("step delight", 0.0),
                ("texels 1", 0.0), // not an estimate's pass: nothing is estimated here
                ("step match", 0.0),
                ("step reduce", 0.0),
                ("step unwrap", 0.0),
            ],
        );
        assert_eq!(v[2], 0.0);
        assert!(v[4] < 0.15 && v[8] - v[7] > 0.3, "{v:?}");
        assert!(!b.long(), "a remake of minutes is not called long");
        // a step that never started (no line said why) leaves the bar too
        let mut b = Bar::new(&steps("generate reduce bake"), false);
        b.step("reduce");
        assert_eq!(b.value(), 0.0);
        // a dropped model with the light left alone
        let mut b = Bar::new(&steps("source reduce unwrap bake"), false);
        b.step("source");
        b.step("reduce");
        assert!(b.value() > 0.1 && !b.long());
    }

    #[test]
    fn a_note_is_read_first_and_the_agent_may_change_the_steps() {
        let mut b = Bar::new(&steps("source reduce bake"), true);
        assert_eq!(b.value(), 0.0);
        b.run(&steps("source reduce bake"), true);
        let read = b.value();
        assert!(read > 0.2);
        // the agent turned the light on: there is much more to do, and the bar stays where it was
        b.run(&steps("source delight reduce bake"), true);
        b.step("source");
        assert_eq!(b.value(), read);
        b.step("bake");
        assert!(b.value() > read);
    }

    #[test]
    fn unknown_and_earlier_steps_change_nothing() {
        let mut b = Bar::default();
        b.step("reduce");
        b.detail("reduce", 0.5);
        assert_eq!(b.value(), 0.0);
        let mut b = Bar::new(&steps("reduce bake"), false);
        b.step("bake");
        let v = b.value();
        b.step("reduce");
        b.detail("bake", f64::NAN);
        assert_eq!(b.value(), v);
    }
}

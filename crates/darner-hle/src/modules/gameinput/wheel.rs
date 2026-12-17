//! Windows racing wheels share the primary pad, including the keyboard-only stand-in.
use super::PadState;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use windows::Gaming::Input::{RacingWheel, RacingWheelReading};

#[derive(Default)]
struct Device {
    wheel: Option<RacingWheel>,
    checked: Option<Instant>,
}

impl Device {
    fn read(&mut self) -> Option<RacingWheelReading> {
        // Refresh even a connected device so unplugging cannot leave a cached pedal held.
        if self.checked.is_none_or(|t| t.elapsed() >= Duration::from_secs(1)) {
            self.checked = Some(Instant::now());
            self.wheel = RacingWheel::RacingWheels().ok().and_then(|list| {
                if list.Size().ok()? == 0 { return None; }
                list.GetAt(0).ok()
            });
        }
        let wheel = self.wheel.as_ref()?;
        if crate::vehicle::seat() != crate::vehicle::Seat::Driver {
            return None;
        }
        let reading = wheel.GetCurrentReading().ok();
        if reading.is_none() {
            self.wheel = None;
        }
        reading
    }
}

pub(super) fn poll(blocked: bool) -> Option<PadState> {
    static DEVICE: Mutex<Device> = Mutex::new(Device { wheel: None, checked: None });
    if blocked {
        return None;
    }
    let r = DEVICE.lock().unwrap_or_else(|e| e.into_inner()).read()?;
    axes(r.Wheel, r.Throttle, r.Brake)
}

fn axes(steering: f64, throttle: f64, brake: f64) -> Option<PadState> {
    let axis = |v: f64| {
        if !v.is_finite() || v.abs() <= 0.02 { return 0.0; }
        (v.signum() * ((v.abs().min(1.0) - 0.02) / 0.98)) as f32
    };
    let left_x = axis(steering);
    let right_trigger = axis(throttle.max(0.0));
    let left_trigger = axis(brake.max(0.0));
    (left_x != 0.0 || right_trigger != 0.0 || left_trigger != 0.0).then_some(PadState {
        left_x, right_trigger, left_trigger, ..Default::default()
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn steering_and_independent_pedals_release_without_overwriting_other_controls() {
        let pad = PadState { buttons: 1, right_x: 0.75, left_x: 0.4, ..Default::default() };
        let apply = |r: Option<PadState>| r.map_or(pad, |w| super::super::with_keys(pad, &w));
        let left = apply(axes(-1.0, 0.51, 0.0));
        assert_eq!((left.left_x, left.right_trigger, left.left_trigger), (-1.0, 0.5, 0.0));
        let right = apply(axes(1.0, 0.0, 1.0));
        assert_eq!((right.left_x, right.right_trigger, right.left_trigger), (1.0, 0.0, 1.0));
        assert_eq!((right.buttons, right.right_x), (1, 0.75));
        assert!(axes(0.01, -1.0, f64::NAN).is_none());
        assert!(poll(true).is_none());
        assert_eq!(apply(axes(0.0, 0.0, 0.0)), pad);
    }
}

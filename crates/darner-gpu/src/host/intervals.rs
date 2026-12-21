/// Durations and absolute changes in microseconds for one reporting window.
pub(super) struct Window {
    pub times: [u32; 5],
    pub changes: Option<[u32; 3]>,
    pub above: [usize; 6],
}

pub(super) fn summarize(times: &mut [u32], changes: &mut Vec<u32>) -> Option<Window> {
    changes.clear();
    if times.is_empty() {
        return None;
    }
    changes.extend(times.windows(2).map(|p| p[0].abs_diff(p[1])));
    times.sort_unstable();
    changes.sort_unstable();
    let at = |xs: &[u32], q: f64| xs[((xs.len() - 1) as f64 * q).round() as usize];
    Some(Window {
        times: [0., 0.5, 0.95, 0.99, 1.].map(|q| at(times, q)),
        changes: (!changes.is_empty()).then(|| [0.5, 0.95, 1.].map(|q| at(changes, q))),
        above: [33_300, 50_000, 100_000, 250_000, 500_000, 1_000_000]
            .map(|limit| times.len() - times.partition_point(|&v| v <= limit)),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn isolated_freeze_is_reported() {
        let mut scratch = Vec::new();
        assert!(summarize(&mut [], &mut scratch).is_none());
        let w = summarize(&mut [10_258_600], &mut scratch).unwrap();
        assert_eq!(w.times, [10_258_600; 5]);
        assert_eq!(w.changes, None);
        assert_eq!(w.above, [1; 6]);
    }

    #[test]
    fn thresholds_are_strict_and_changes_follow_presentation_order() {
        let mut scratch = Vec::new();
        let w = summarize(
            &mut [33_300, 1_000_000, 50_000, 100_000, 250_000, 500_000],
            &mut scratch,
        )
        .unwrap();
        assert_eq!(w.above, [5, 4, 3, 2, 1, 0]);
        assert_eq!(w.changes.unwrap()[2], 966_700);
        let cap = scratch.capacity();
        let w = summarize(&mut [20, 10], &mut scratch).unwrap();
        assert_eq!(w.times, [10, 20, 20, 20, 20]);
        assert_eq!(w.changes, Some([10; 3]));
        assert_eq!(scratch.capacity(), cap);
        assert_eq!(summarize(&mut [1], &mut scratch).unwrap().changes, None);
    }
}

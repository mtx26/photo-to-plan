//! Answers of Python 3.13, to the bit.
use quick::maths::{round, sum};
use quick::paint::{edges, triangles};

#[test]
fn sums_and_rounds_are_those_of_python() {
    assert_eq!(sum([0.1; 10]), 1.0); // one by one they give 0.9999999999999999
    assert_eq!([round(2.675, 2), round(0.0005, 3), round(1.0005, 3), round(-0.0015, 3)], [2.67, 0.001, 1.0, -0.002]);
}

#[test]
fn a_box_has_its_twelve_edges_and_a_cut_face_none_more() {
    let p = |i: usize| [(i & 1) as f64, (i >> 1 & 1) as f64, (i >> 2) as f64];
    let faces = [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]].map(|f| f.map(p));
    let whole: Vec<_> = faces.iter().map(|f| (false, &f[..])).collect();
    assert_eq!(edges(&whole).len(), 12);
    let cut: Vec<[_; 3]> = faces.iter().flat_map(|f| triangles(f).into_iter().map(|t| t.map(|i| f[i]))).collect();
    assert_eq!(cut.len(), 12);
    assert_eq!(edges(&cut.iter().map(|f| (false, &f[..])).collect::<Vec<_>>()).len(), 12);
}

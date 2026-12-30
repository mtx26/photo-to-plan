//! The photos, and the pictures made for who looks: a part of a photo, words on it, two side by side.
use sha1::{Digest, Sha1};
use std::{collections::VecDeque, path::{Path, PathBuf}, sync::{Arc, Mutex}};

const OPENED: usize = 12; // photos kept as pixels: some 8 MB each, and 30 ms to read again
const QUALITY: u8 = 90;
const ACROSS: f64 = 65535.; // pixels: no picture is larger

#[derive(Clone)]
pub struct Image {
    pub wide: usize,
    pub high: usize,
    pub pixels: Vec<u8>, // three for each
}

impl Image {
    pub fn new(wide: usize, high: usize) -> Self {
        Image { wide, high, pixels: vec![0; 3 * wide * high] }
    }

    /// A part of it, [left, top, wide, high] in its pixels, as large as asked. Each pixel is read at as many places as it covers.
    pub fn part(&self, [x, y, w, h]: [f64; 4], wide: usize, high: usize) -> Image {
        // the places read across, or down, for one pixel after the other: which pixel, and how much of it counts
        let reads = |from: f64, long: f64, many: usize, most: usize| -> Vec<Vec<(usize, f32)>> {
            let each = long / many as f64;
            let n = each.ceil().max(1.) as usize;
            (0..many).map(|i| {
                let mut of: Vec<(usize, f32)> = vec![];
                for j in 0..n {
                    let v = (from + ((i * n + j) as f64 + 0.5) * each / n as f64 - 0.5).clamp(0., most as f64 - 1.);
                    for (at, much) in [(v as usize, 1. - v.fract()), ((v as usize + 1).min(most - 1), v.fract())] {
                        let much = (much / n as f64) as f32;
                        match of.iter_mut().find(|o| o.0 == at) {
                            Some(o) => o.1 += much,
                            None => of.push((at, much)),
                        }
                    }
                }
                of
            }).collect()
        };
        let (across, down) = (reads(x, w, wide, self.wide), reads(y, h, high, self.high));
        let (first, last) = (across[0][0].0, across.iter().flatten().map(|a| a.0).max().unwrap() + 1);
        let mut out = Image::new(wide, high);
        let mut sum = vec![0f32; 3 * (last - first)];
        for (to, rows) in out.pixels.chunks_exact_mut(3 * wide).zip(&down) {
            sum.fill(0.);
            for &(j, much) in rows {
                let row = &self.pixels[3 * (j * self.wide + first)..3 * (j * self.wide + last)];
                sum.iter_mut().zip(row).for_each(|(s, p)| *s += f32::from(*p) * much);
            }
            for (to, of) in to.as_chunks_mut::<3>().0.iter_mut().zip(&across) {
                let mut c = [0.5f32; 3];
                for &(i, much) in of {
                    (0..3).for_each(|k| c[k] += sum[3 * (i - first) + k] * much);
                }
                *to = c.map(|v| v as u8);
            }
        }
        out
    }

    pub fn paste(&mut self, other: &Image, left: usize, top: usize) {
        let n = 3 * other.wide.min(self.wide.saturating_sub(left));
        for (j, row) in other.pixels.chunks_exact(3 * other.wide).enumerate().take(self.high.saturating_sub(top)) {
            let at = 3 * ((top + j) * self.wide + left);
            self.pixels[at..at + n].copy_from_slice(&row[..n]);
        }
    }

    fn dot(&mut self, x: i64, y: i64, colour: [u8; 3]) {
        if x >= 0 && y >= 0 && (x as usize) < self.wide && (y as usize) < self.high {
            let at = 3 * (y as usize * self.wide + x as usize);
            self.pixels[at..at + 3].copy_from_slice(&colour);
        }
    }

    pub fn line(&mut self, a: [f64; 2], b: [f64; 2], colour: [u8; 3]) {
        // only what is over the picture: a line may go very far
        let (mut from, mut to) = (0f64, 1f64);
        for (k, size) in [(0, self.wide as f64), (1, self.high as f64)] {
            if a[k] != b[k] {
                let (p, q) = ((-1. - a[k]) / (b[k] - a[k]), (size + 1. - a[k]) / (b[k] - a[k]));
                (from, to) = (from.max(p.min(q)), to.min(p.max(q)));
            }
        }
        let n = ((to - from) * (b[0] - a[0]).abs().max((b[1] - a[1]).abs())).ceil().max(1.);
        for i in 0..=if from <= to { n as i64 } else { -1 } {
            let [x, y] = [0, 1].map(|k| (a[k] + (from + (to - from) * i as f64 / n) * (b[k] - a[k])).round() as i64);
            self.dot(x, y, colour);
        }
    }

    /// Thin lines, numbered in pixels of the full photo: `from`, its corner there, `k` times larger here.
    pub fn ruler(&mut self, from: [f64; 2], k: f64) {
        let step = [2, 5, 10, 20, 50, 100, 200, 500].into_iter().map(f64::from).find(|s| s * k * 12. >= self.wide as f64).unwrap_or(1000.);
        for (a, long) in [self.wide, self.high].into_iter().enumerate() {
            let mut g = (from[a] / step).ceil() * step;
            while (g - from[a]) * k < long as f64 {
                let q = ((g - from[a]) * k) as usize;
                for i in 0..if a == 0 { self.high } else { self.wide } {
                    let at = 3 * if a == 0 { i * self.wide + q } else { q * self.wide + i };
                    self.pixels[at..at + 3].iter_mut().for_each(|c| *c += (255 - *c) / 3);
                }
                let (left, top) = if a == 0 { (q + 3, 3) } else { (3, q + 3) };
                self.write(&g.to_string(), left, top);
                g += step;
            }
        }
    }

    /// A rectangle, by two of its corners: one point of it at least.
    pub fn fill(&mut self, a: [f64; 2], b: [f64; 2], colour: [u8; 3]) {
        let [x, y] = [0, 1].map(|k| a[k].max(0.) as i64..=b[k].min(ACROSS) as i64);
        y.for_each(|j| x.clone().for_each(|i| self.dot(i, j, colour)));
    }

    /// Words, white with a dark edge: to be read on any photo.
    pub fn write(&mut self, said: &str, left: usize, top: usize) {
        use font8x8::UnicodeFonts;
        let letter = |c: char| font8x8::BASIC_FONTS.get(c).or_else(|| font8x8::LATIN_FONTS.get(c)).unwrap_or_default();
        for (colour, edge) in [([0; 3], 1i64), ([255; 3], 0)] {
            for (n, c) in said.chars().enumerate() {
                for (j, bits) in letter(c).into_iter().enumerate() {
                    for i in (0..8).filter(|i| bits >> i & 1 == 1) {
                        let (x, y) = ((left + 2 * (8 * n + i)) as i64, (top + 2 * j) as i64);
                        for dy in -edge..=1 + edge {
                            for dx in -edge..=1 + edge {
                                self.dot(x + dx, y + dy, colour);
                            }
                        }
                    }
                }
            }
        }
    }

    pub fn jpeg(&self) -> Result<Vec<u8>, String> {
        let mut out = Vec::with_capacity(self.pixels.len() / 8);
        let (w, h) = (u16::try_from(self.wide).map_err(|e| e.to_string())?, u16::try_from(self.high).map_err(|e| e.to_string())?);
        jpeg_encoder::Encoder::new(&mut out, QUALITY).encode(&self.pixels, w, h, jpeg_encoder::ColorType::Rgb).map_err(|e| e.to_string())?;
        Ok(out)
    }
}

/// The images of a place, in their folder, each under what tells its content (`keep`): an image is never replaced, and the plan says which one it is
/// now. What is taken back, or tried apart, so has its own.
pub struct Photos {
    folder: PathBuf,
    opened: Mutex<VecDeque<(String, Arc<Image>)>>,
}

impl Photos {
    pub fn new(folder: PathBuf) -> Self {
        Photos { folder, opened: Mutex::default() }
    }

    /// Takes in an image, and tells its name.
    pub fn keep(&self, from: &Path) -> Result<String, String> {
        let said = |e: std::io::Error| format!("{}: {e}", from.display());
        let data = std::fs::read(from).map_err(said)?;
        let name: String = Sha1::digest(&data).iter().map(|b| format!("{b:02x}")).collect();
        let to = self.folder.join(&name);
        if !to.exists() {
            let new = self.folder.join(format!("{name}.{:?}.new", std::thread::current().id()));
            std::fs::write(&new, &data).and_then(|()| std::fs::File::open(&new)?.sync_all()).and_then(|()| {
                // the other program has the same file under another name: replaced there, never written over
                let mut may = std::fs::metadata(&new)?.permissions();
                may.set_readonly(true);
                std::fs::set_permissions(&new, may)?;
                std::fs::rename(&new, &to)
            }).map_err(said)?;
        }
        Ok(name)
    }

    /// The file of an image; a name is never a way to another folder.
    pub fn path(&self, id: &str) -> Option<PathBuf> {
        (!id.is_empty() && !id.starts_with('.') && !id.contains(['/', '\\', '\0'])).then(|| self.folder.join(id))
    }

    pub fn open(&self, id: &str) -> Result<Arc<Image>, String> {
        if let Some((_, im)) = self.opened.lock().unwrap().iter().find(|o| o.0 == id) {
            return Ok(im.clone());
        }
        let path = self.path(id).ok_or("no such photo")?;
        let said = |e: &dyn std::fmt::Display| format!("the image of {id} cannot be read: {e}");
        let reader = image::ImageReader::open(&path).map_err(|e| said(&e))?.with_guessed_format().map_err(|e| said(&e))?;
        let mut decoder = reader.into_decoder().map_err(|e| said(&e))?;
        // a file put there by other means may still say how the phone was held
        let turned = image::ImageDecoder::orientation(&mut decoder).unwrap_or(image::metadata::Orientation::NoTransforms);
        let mut im = image::DynamicImage::from_decoder(decoder).map_err(|e| said(&e))?;
        im.apply_orientation(turned);
        let im = im.into_rgb8();
        let im = Arc::new(Image { wide: im.width() as usize, high: im.height() as usize, pixels: im.into_raw() });
        let mut opened = self.opened.lock().unwrap();
        opened.retain(|o| o.0 != id);
        opened.push_front((id.into(), im.clone()));
        opened.truncate(OPENED);
        Ok(im)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_photo_is_in_its_folder() {
        let photos = Photos::new("photos".into());
        assert!(photos.path("a-1").is_some());
        for id in ["", ".", "..", "../a", "/etc/a", "a/../../b", "a\\b", "a\0"] {
            assert!(photos.path(id).is_none(), "{id}");
        }
    }

    #[test]
    fn a_part_is_the_mean_of_what_it_covers() {
        let mut im = Image::new(4, 2);
        for (i, p) in im.pixels.as_chunks_mut::<3>().0.iter_mut().enumerate() {
            *p = [10 * i as u8, 0, 255];
        }
        assert_eq!(im.part([0., 0., 4., 2.], 4, 2).pixels, im.pixels);
        assert_eq!(im.part([0., 0., 4., 2.], 2, 1).pixels, [25, 0, 255, 45, 0, 255]);
        assert_eq!(im.part([2., 1., 2., 1.], 2, 1).pixels, [60, 0, 255, 70, 0, 255]);
    }
}

import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import track_organize as T


def _touch(path):
    with open(path, "wb") as fh:
        fh.write(b"x")


def make_lib(folders, loose, per_folder=2):
    d = tempfile.mkdtemp()
    for f, n in folders.items():
        os.makedirs(os.path.join(d, f))
        for i in range(n):
            _touch(os.path.join(d, f, f"a{i} - b{i}.mp3"))
    for name in loose:
        _touch(os.path.join(d, name))
    return d


def plan_of(d):
    _, plan = T.build_plan(d)
    return {os.path.basename(p["src"]): p for p in plan}


class SplitTests(unittest.TestCase):
    def test_x_band_stays_whole(self):
        self.assertEqual(T.sub_artists("X-Band"), ["X-Band"])

    def test_x_separator(self):
        self.assertEqual(T.sub_artists("Lil Uzi Vert x Gunna"), ["Lil Uzi Vert", "Gunna"])

    def test_feat_is_credited(self):
        self.assertEqual(T.sub_artists("Ali feat. Bob"), ["Ali", "Bob"])
        self.assertEqual(T.sub_artists("Ali (ft. Bob)"), ["Ali", "Bob"])

    def test_name_with_comma_kept(self):
        self.assertEqual(T.sub_artists("Tyler, The Creator"), ["Tyler, The Creator"])


class SpamTests(unittest.TestCase):
    def check(self, name, want):
        self.assertEqual(T.clean_stem(name), want)

    def test_site_and_channel_tags_removed(self):
        self.check("Drake - Hotline Bling - radiojavan.mp3", "Drake - Hotline Bling")
        self.check("Drake - Hotline Bling (www.site.com).mp3", "Drake - Hotline Bling")
        self.check("Drake - Hotline Bling [@mychannel].mp3", "Drake - Hotline Bling")
        self.check("Drake - Hotline Bling @musicchannel.mp3", "Drake - Hotline Bling")
        self.check("Hotline Bling - Drake | Download from Nex1Music.mp3", "Hotline Bling - Drake")
        self.check("Artist_Title_ahangify.mp3", "Artist_Title")

    def test_persian_download_tag_removed(self):
        self.check("شادمهر عقیلی - کلید - دانلود از رادیو جوان.mp3", "شادمهر عقیلی - کلید")
        self.check("شادمهر - کلید (دانلود از ملوواز).mp3", "شادمهر - کلید")

    def test_real_titles_survive(self):
        self.check("Get Lucky - Daft Punk.mp3", "Get Lucky - Daft Punk")
        self.check("Follow Me - Artist.mp3", "Follow Me - Artist")
        self.check("Artist - Download.mp3", "Artist - Download")
        self.check("Mr.Jones - Song.mp3", "Mr.Jones - Song")


class LibraryTests(unittest.TestCase):
    def test_partial_name_maps_to_existing_folder(self):
        d = make_lib({"Shad Name": 3}, ["Shad - Song.mp3"])
        p = plan_of(d)["Shad - Song.mp3"]
        self.assertEqual(p["artist_folder"], "Shad Name")
        self.assertEqual(p["status"], "exists")

    def test_feat_goes_to_bigger_folder(self):
        d = make_lib({"Big Artist": 8, "Small Artist": 2},
                     ["Small Artist feat Big Artist - Song.mp3"])
        self.assertEqual(plan_of(d)["Small Artist feat Big Artist - Song.mp3"]["artist_folder"], "Big Artist")

    def test_title_never_lost(self):
        d = make_lib({"Some Artist": 3}, ["01 - Some Artist - My Title (320).mp3", "My Song - Some Artist.mp3"])
        for p in plan_of(d).values():
            self.assertIn("title", p)
            self.assertTrue(p.get("title"))

    def test_garbage_names_do_not_crash(self):
        d = make_lib({}, ["___.mp3", "-.mp3", "()[].mp3", "1.mp3", "  .mp3", "a_b_c_d_e_f.mp3"])
        T.build_plan(d)


class SuggestTests(unittest.TestCase):
    def test_suggest_prefers_name_in_filename(self):
        r = T.suggest_artists("Ali feat Bob - Song.mp3", "", ["Bob", "Zed"])
        self.assertEqual(r[0], "Bob")

    def test_suggest_filters_by_query(self):
        self.assertEqual(T.suggest_artists("x.mp3", "sha", ["Shad Name", "Bob"]), ["Shad Name"])


if __name__ == "__main__":
    unittest.main()

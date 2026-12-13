# How Track Organize tells the artist from the title

Goal: for each loose audio file, decide **artist** and **title** from the file name alone
(ID3 tags help when present), then put the file in the right artist folder.

## 1. Clean the name
Unicode-normalise (NFKC); unify dashes; strip site tags (`www.x.com`, `[site]`), junk prefixes
(`[HQ]`, `NEW -`, `Track 05`), disc/track numbers (`1_4 -`, `01.`, `11 -`), and noise suffixes
(`(320)`, `[HQ]`, `copy`, `(1)`, `official audio`).

### Promo / spam tags
Downloaded files often carry ads next to the artist or title: a site name, a channel id, a URL,
"download from …". They are removed in `strip_spam` (file names **and** ID3 tags):
bracketed groups that contain only ad words; whole first/last ` - ` or `|` parts that are only ads;
loose URLs, `@ids` and known site names inside a part. A part is "only ads" if nothing but
urls / ids / site names / call-to-action words remain. Real titles (`Get Lucky`, `Follow Me`,
`Download`) are never removed because call-to-action words alone are not enough.

## 2. Split into parts
- `dash`: `A - B` (or more parts)
- `under`: underscore-separated tokens, or 3+ hyphenated words
- `single`: one part only

## 3. Decide the order (the hard part) — evidence, not a fixed rule
Names are ambiguous (`Title - Artist` vs `Artist - Title`), so every file is scored by evidence:
1. **ID3 tags** (artist/title) if sensible.
2. **Existing folders**: a part that equals a folder name is an artist.
3. **Library frequency**: artists repeat across many files; titles rarely do.
4. **Per-source habit**: files from the same source share a *signature*
   (`disc`, `numdot`, `numdash`, `numunder`, `none`, plus quality/official markers).
   The order that wins inside a signature (learned iteratively, excluding the file's own vote)
   is applied to its weak files; with no evidence, a default per signature is used.
5. Close call → status **guess** (shown in the preview for review) rather than silently wrong.

## 4. Artists in a name
- Split credits: `,` `&` ` x ` `and` `و` `;` double-space, `feat` / `ft` / `featuring` / `فیت`.
  (`X-Band` and `Tyler, The Creator` must stay whole.)
- Main artist: an existing folder wins; if several have folders, the bigger/better-known one;
  otherwise the first well-known credited artist.
- Partial names map to a folder when unique: `Shad` → `Shad Name`.
- Typos/transpositions alias to known artists (length ≥ 7, similarity ≥ 0.90 — strict on purpose).
- Underscore names: find the artist span by n-gram strength, never merging across brackets or digits.

## 5. Safety
- Title is never lost: a rename is kept only if the title is present and the new name isn't much shorter.
- Preview before anything moves; every move is logged, **Undo** restores it; name clashes get `(2)`.
- Unknown → `_Unsorted`, never a guessed new folder.

## 6. Test method
Generate synthetic libraries with known ground truth in many naming styles (+ typos, swapped order,
numbers, junk), run the planner, measure folder accuracy and title loss. Wrong answers should
mostly be flagged `guess`/`unknown`.

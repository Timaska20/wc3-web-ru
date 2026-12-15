from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import io
from contextlib import redirect_stdout

spec=importlib.util.spec_from_file_location('coverage',Path(__file__).resolve().parents[1] / 'scripts' / 'compare-resource-coverage.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
assert m.classify('war3.w3mod:_de.w3mod:UI\\foo.dds') == ('DE','ui/foo.dds')
assert m.classify('war3.w3mod:_locales\\ruru.w3mod:ui\\text.fdf') == ('ruRU','ui/text.fdf')
assert m.classify('war3.w3mod:_locales\\enus.w3mod:ui\\text.fdf') is None
assert m.classify('war3.w3mod:_deprecated.w3mod:foo.mdx') == ('deprecated','foo.mdx')
assert m.classify('war3.w3mod:_de.w3mod:_x.w3mod:foo') == ('DE','_x.w3mod:foo')
with TemporaryDirectory() as td:
    p=Path(td);d=p/'mirror';d.mkdir();(d/'ui').mkdir();(d/'ui/foo.dds').write_bytes(b'dds');(d/'ui/text.fdf').write_bytes(b'fdf');(d/'audio.wav').write_bytes(b'wav')
    listing=p/'list';listing.write_text('10\twar3.w3mod:_de.w3mod:ui\\foo.dds\n10\twar3.w3mod:_de.w3mod:ui\\absent.dds\n10\twar3.w3mod:_locales\\ruru.w3mod:ui\\text.fdf\n10\twar3.w3mod:audio.ogg\n10\twar3.w3mod:_locales\\enus.w3mod:ui\\english.fdf\n')
    fallback=p/'fallback';fallback.write_text('#comment\n_de.w3mod/ui/foo.dds\n_de.w3mod/ui/absent.dds\n_hd.w3mod/ui/unlisted.dds\n')
    buf=io.StringIO()
    with redirect_stdout(buf):m.compare(listing,d,fallback)
    s=buf.getvalue();assert 'base: точные=0, с другим расширением=1, не найдены=0' in s,s
    assert 'ruRU: точные=1, с другим расширением=0, не найдены=0' in s,s
    assert 'имя в CASC; в папке только без слоя: 1' in s,s
    assert 'имя в CASC; в папке нет обоих путей: 1' in s,s
    assert 'нет имени в CASC-списке: 1' in s,s
print('PASS exact, converted extension, layered vs unlayered, locale filtering, unlisted, missing')

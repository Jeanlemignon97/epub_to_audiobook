"""Generate an original, redistributable demo book for the local tour and tests."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo

chapters = [
    ('Le départ', 'Le quai était presque vide. Au bout de la jetée, une lampe jaune tremblait dans le vent.\nLéa posa sa valise et tendit l’oreille. Un bateau approchait.'),
    ('Au large', 'La mer avait pris la couleur de l’encre. Sur le pont, le capitaine lui tendit une carte.\n« Voyez-vous ce point, tout au nord ? C’est là que nous allons. »'),
    ('Le phare', 'Ils arrivèrent au lever du jour. Le faisceau du phare s’éteignit et les premières maisons apparurent entre les pins.\nLéa reconnut le toit bleu de son enfance.'),
]
def write_sample(path):
    with ZipFile(path,'w') as z:
        def add(name,text):
            z.writestr(ZipInfo(name),text.encode())
        add('mimetype','application/epub+zip')
        add('META-INF/container.xml','<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        add('book.opf','''<package version="3.0" xmlns="http://www.idpf.org/2007/opf" unique-identifier="id">
          <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
            <dc:identifier id="id">urn:uuid:ad187f98-9936-4f82-b116-84416a337bb8</dc:identifier>
            <dc:title>La traversée</dc:title><dc:language>fr</dc:language><dc:creator>Liséo</dc:creator>
            <meta property="dcterms:modified">2026-12-14T00:00:00Z</meta>
          </metadata><manifest><item id="nav" properties="nav" href="nav.xhtml" media-type="application/xhtml+xml"/>
          <item id="story" href="story.xhtml" media-type="application/xhtml+xml"/></manifest>
          <spine><itemref idref="story"/></spine></package>''')
        def page(title,body):
            return f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="fr"><head><title>{title}</title></head><body>{body}</body></html>'
        links=''.join(f'<li><a href="story.xhtml#p{i}">{title}</a></li>' for i,(title,_) in enumerate(chapters))
        add('nav.xhtml',page('Sommaire','<nav epub:type="toc"><ol>'+links+'</ol></nav>'))
        add('story.xhtml',page('La traversée',''.join(f'<h2 id="p{i}">{title}</h2><p>{body.replace(chr(10),"<br/>")}</p>' for i,(title,body) in enumerate(chapters))))

if __name__=='__main__':
    write_sample(Path(__file__).parent/'web/public/traversee.epub')

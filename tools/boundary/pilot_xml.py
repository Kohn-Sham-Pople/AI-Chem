"""Streaming VASP 5.4.4 static output reader. Keep only bounded scientific fields."""
from decimal import Decimal, localcontext
import hashlib
import os
from xml.parsers import expat

from ai_chem_input.errors import InputError, require
from ai_chem_input.incar import boolean, number
from ai_chem_input.paths import open_read, pin

# One fixed 80-ion static workload. Allow roughly 3x the measured 337 MiB.
MAX_BYTES = 1024**3
BLOCK = 64*1024
VASP_VERSIONS = frozenset(('5.4.4','5.4.4.18Apr17-6-g9f103f2a35'))
REQUIRED = {'e_fr_energy','e_0_energy','e_wo_entrp'}
PARALLEL = {'NPAR','NCORE','KPAR','NCORES_PER_BAND','NCORES_PER_KPOINT'}
ENERGY_METHOD = {'ISMEAR','SIGMA','PSTRESS','IVDW','LUSE_VDW','LVDW'}
DISPERSION_ENERGY = {'EDISP','E_DISP','EVDW','E_VDW','EDISPERSION','E_DISPERSION',
                     'E_VDW_D3','E_DISP_CORR','E_DISPERSION_CORRECTION'}
METHOD = {'EDIFF','ISPIN','LSORBIT','LNONCOLLINEAR','LDAU','LDAUTYPE','ENCUT','NSW',
          'LASPH','EMIN','EMAX','PREC'} | PARALLEL | ENERGY_METHOD | DISPERSION_ENERGY


def consistent(label, *printed):
    """Require a common rounding interval at the last *printed* decimal places."""
    values = [number(v) for v in printed]
    with localcontext() as ctx:
        ctx.prec = 100
        intervals = []
        for value in values:
            q = value.as_tuple().exponent
            require(-40 <= q <= 0 and len(value.as_tuple().digits) <= 48,'PILOT_ENERGY_FORMAT')
            half = Decimal(5).scaleb(q-1)
            intervals.append((value-half,value+half))
        # A collision at only one ambiguous tie does not demonstrate agreement.
        require(max(a for a,b in intervals) < min(b for a,b in intervals),label,repr(printed))


def parse(path):
    parser = expat.ParserCreate()
    stack, names, seen, vocabulary = [], [], set(), set()
    data = dict(generator={},species=[],incar={},effective={},energies={},steps=[],forces=[],lasph=[])
    cells = []
    text = field_type = None
    size = retained = 0
    digest = hashlib.sha256()

    def unique(key):
        require(key not in seen,'PILOT_XML_DUPLICATE',key)
        seen.add(key)

    def start(tag,attrs):
        nonlocal text,field_type
        require(text is None and len(stack) < 48 and len(attrs) <= 32 and len(tag) <= 64
                and ':' not in tag and 'xmlns' not in attrs,'PILOT_XML_STRUCTURE')
        vocabulary.update([tag,*attrs])
        require(len(vocabulary) <= 512,'PILOT_XML_VOCABULARY')
        name = attrs.get('name','').strip()
        if len(stack)>1 and stack[1]=='parameters':
            name = name.upper()
        stack.append(tag)
        names.append(name)
        p = tuple(stack)
        if len(p) == 1:
            require(tag == 'modeling','OPEN_D_XML_ROOT')
        if tag in ('modeling','generator','incar','parameters','atominfo','calculation'):
            require(len(p) == (1 if tag == 'modeling' else 2),'PILOT_XML_STRUCTURE')
            unique(tag)
        if tag == 'scstep':
            require(p == ('modeling','calculation','scstep') and len(data['steps']) < 60,'PILOT_SCF')
            data['steps'].append({})
        if tag == 'energy' and p[1:2] == ('calculation',):
            require(p[2:] in (('energy',),('scstep','energy')),'PILOT_XML_STRUCTURE')
            unique('energy'+(str(len(data['steps'])) if len(p)==4 else ''))
        if tag == 'varray' and name == 'forces':
            require(p[1:] == ('calculation','varray'),'PILOT_FORCES')
            unique('forces')
        if p[1:] == ('atominfo','array') and name == 'atoms':
            unique('atoms')
        if p[1:2] == ('generator',) and name.lower() in ('program','version','subversion','platform'):
            require(p[1:]==('generator','i') and name==name.lower() and attrs.get('type','string')=='string',
                    'PILOT_GENERATOR_FIELD',name)
            unique(name)
        elif p[1:-1] == ('incar',):
            require(tag in ('i','v') and name,'PILOT_INCAR_ECHO')
        elif p[1:2] == ('parameters',) and name in METHOD:
            require(tag in ('i','v'),'PILOT_EFFECTIVE_METHOD',name)
        elif p[1:-1] == ('atominfo','array','set','rc') and names[2] == 'atoms':
            require(tag == 'c','PILOT_SPECIES')
        elif p[1:-1] in (('calculation','energy'),('calculation','scstep','energy')):
            require(tag == 'i' and name and attrs.get('type','float')=='float','PILOT_ENERGY')
        elif p[1:-1] == ('calculation','varray') and names[2] == 'forces':
            require(tag == 'v','PILOT_FORCES')
        else:
            return
        field_type = attrs.get('type')
        if name.upper() in (ENERGY_METHOD | DISPERSION_ENERGY) and p[1] in ('incar','parameters'):
            expected = {'ISMEAR':'int','IVDW':'int','LUSE_VDW':'logical','LVDW':'logical'}.get(name.upper(),'float')
            require(tag=='i' and field_type in (None,expected),'PILOT_ENERGY_METHOD_TYPE',name)
        if name.upper() == 'LASPH' and p[1] in ('incar','parameters'):
            require(tag=='i' and field_type in (None,'logical'),'PILOT_LASPH_TYPE')
        if name.upper() == 'PREC' and p[1] in ('incar','parameters'):
            require(tag=='i' and field_type in (None,'string'),'PILOT_PREC_TYPE')
        text = []

    def chars(value):
        nonlocal retained
        if text is not None:
            retained += len(value)
            require(retained <= 2**20 and len(text) < 1024,'PILOT_XML_FIELDS')
            text.append(value)

    def end(tag):
        nonlocal text,retained
        p = tuple(stack)
        if text is not None:
            raw = ''.join(text)
            text = None
            name = names[-1]
            # Retain the printed PREC spelling and padding for the output review.
            value = raw if name.upper()=='PREC' and p[1] in ('incar','parameters') else raw.strip()
            retained += len(name)+64
            require(retained <= 2**20,'PILOT_XML_FIELDS')
            if p[1] == 'generator':
                data['generator'][name] = raw
            elif p[1] == 'incar':
                key = name.upper()
                if key == 'LASPH':
                    # VASP 5.4.4 can serialize this logical scalar more than once.
                    logical = boolean(value)
                    records = data['lasph']
                    if records:
                        require(records[0]['type']==field_type=='logical','PILOT_LASPH_TYPE')
                        require(logical==records[0]['logical'],'PILOT_LASPH_CONFLICT')
                    records.append(dict(type=field_type,raw=raw,logical=logical))
                else:
                    require(key not in data['incar'],'PILOT_INCAR_DUPLICATE',key)
                data['incar'].setdefault(key,value)
            elif p[1] == 'parameters':
                data['effective'].setdefault(name,[]).append(value)
            elif p[1] == 'atominfo':
                cells.append(value)
            elif tag == 'v':
                data['forces'].append(value.split())
            else:
                energies = data['steps'][-1] if p[2]=='scstep' else data['energies']
                require(name not in energies,'PILOT_DUPLICATE_ENERGY',name)
                number(value)
                energies[name] = value
        if p[1:] == ('atominfo','array','set','rc') and names[2] == 'atoms':
            require(len(cells)==2,'PILOT_SPECIES')
            data['species'].append(tuple(cells))
            cells.clear()
        stack.pop()
        names.pop()

    def reject(*args):
        raise InputError('OPEN_D_XML_DOCTYPE')

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = parser.ExternalEntityRefHandler = reject
    parser.ProcessingInstructionHandler = parser.StartCdataSectionHandler = reject
    with open_read(path) as stream:
        def stamp(st):
            return pin(st),st.st_ctime_ns
        before = stamp(os.fstat(stream.fileno()))
        require(before[0][2] <= MAX_BYTES,'SOURCE_LIMIT')
        while True:
            block = stream.read(BLOCK)
            size += len(block)
            require(size <= MAX_BYTES,'SOURCE_LIMIT')
            digest.update(block)
            try:
                parser.Parse(block,not block)
            except expat.ExpatError as exc:
                raise InputError('OPEN_D_XML_MALFORMED',str(exc)) from None
            # Also bound unfinished tokens/comments retained inside legacy Expat.
            require(size-parser.CurrentByteIndex <= 4*BLOCK,'PILOT_XML_TOKEN')
            if not block:
                break
        require(size == before[0][2] and before == stamp(os.fstat(stream.fileno())) ==
                stamp(os.stat(path,follow_symlinks=False)),'SOURCE_CHANGED')
    generator = data['generator']
    require(generator.get('program','vasp').strip()=='vasp','PILOT_PROGRAM')
    data['version'] = generator.get('version','').strip()
    require(data['version'] in VASP_VERSIONS,'PILOT_VERSION')
    require('calculation' in seen and data['steps'],'PILOT_STATIC')
    require(REQUIRED <= data['energies'].keys() and all(REQUIRED <= e.keys() for e in data['steps']),
            'PILOT_ENERGY')
    data['pin'] = dict(size_bytes=size,sha256=digest.hexdigest())
    return data

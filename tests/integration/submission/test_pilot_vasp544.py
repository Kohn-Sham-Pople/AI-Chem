"""VASP 5.4.4 output conventions from the 40058 diagnostic, synthetic files only."""
import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.incar import parse_incar
from ai_chem_input.paths import inspect
from ai_chem_input.provenance import sha256
from test_open_d_pilot import outputs, pilot


LAYOUT = """ running on   32 total cores
 distrk:  each k-point on   32 cores,    1 groups
 distr:  one band on    8 cores,    4 groups
"""
LASPH = '<i name="LASPH" type="logical">T</i>'


@pytest.fixture
def field_output(outputs):
    root = outputs.root
    incar = root/'INCAR'
    with incar.open('a') as f:
        f.write('LASPH=.TRUE.\nEMAX=20.00\nEMIN=-20.00\nPREC=Accurate\nNPAR=4\n')
    outputs.plan['inputs']['INCAR'] = inspect(incar)
    outputs.plan['protocol_incar'] = parse_incar(incar.read_bytes()).tags
    xml = root/'vasprun.xml'
    extra = LASPH*2 + '<i name="EMAX">20.00000000</i><i name="EMIN">-20.00000000</i>'
    extra += '<i type="string" name="PREC">accurate</i>'
    xml.write_text(xml.read_text().replace('</incar>',extra+'</incar>').replace(
        '</parameters>','<separator name="electronic">'+LASPH+'</separator></parameters>'))
    with (root/'OUTCAR').open('a') as f:
        f.write(' LASPH = T   aspherical contributions\n NCORES_PER_BAND = 8\n')
    return outputs


def replace(path,old,new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old,new,1))


@pytest.mark.parametrize('source',['OUTCAR','joined.log','both'])
def test_observed_conventions(pilot,field_output,source):
    root,plan = field_output.root,field_output.plan
    if source!='joined.log':
        with (root/'OUTCAR').open('a') as f:
            f.write(LAYOUT)
    joined = LAYOUT.encode() if source!='OUTCAR' else None
    before = {p:inspect(p) for p in root.iterdir()}
    review = pilot.science.science_measurements(root,plan,None,joined)
    assert review['lasph']==dict(count=2,records=[dict(type='logical',raw='T',logical=True)]*2,outcar=['T'])
    assert review['effective_echoes']['LASPH']==['T']
    runtime = review['parallelization']
    assert runtime['npar_verification']=='EFFECTIVE_RUNTIME'
    assert runtime['npar_xml_incar'] is None
    assert (runtime['npar'],runtime['ncore'],runtime['kpar'])==(4,8,1)
    assert runtime['complete_sources']==(['OUTCAR','joined.log'] if source=='both' else [source])
    if joined:
        assert review['joined_sha256']==sha256(joined)
    assert before=={p:inspect(p) for p in root.iterdir()}


def test_logical_spelling_and_consistent_parallel_echoes(pilot,field_output):
    root = field_output.root
    xml = root/'vasprun.xml'
    replace(xml,LASPH,LASPH.replace('>T<','> .TRUE. <'))
    replace(xml,'</incar>','<i name="NPAR" type="int">4</i></incar>')
    replace(xml,'</separator>','<i name="KPAR">1</i><i name="NCORE">8</i><i name="NPAR">4</i></separator>')
    result = pilot.science.science_measurements(root,field_output.plan,None,LAYOUT.encode())
    assert [e['raw'] for e in result['lasph']['records']]==[' .TRUE. ','T']
    assert result['parallelization']['npar_xml_incar']=='4'


@pytest.mark.parametrize('old,new,code',[
    (LASPH,LASPH.replace('>T<','>F<'),'PILOT_LASPH_CONFLICT'),
    (LASPH,LASPH.replace('>T<','>yes<'),'INCAR_BOOLEAN'),
    (LASPH,LASPH.replace('logical','string'),'PILOT_LASPH_TYPE'),
    (LASPH,'<i name="LASPH">T</i>','PILOT_LASPH_TYPE'),
    (LASPH,'<v name="LASPH" type="logical">T</v>','PILOT_LASPH_TYPE'),
    (LASPH*2,LASPH+LASPH.replace('logical','int'),'PILOT_LASPH_TYPE'),
    (LASPH+'</separator>',LASPH.replace('>T<','>F<')+'</separator>','PILOT_EFFECTIVE_METHOD:LASPH'),
    ('</incar>','<i name="EMAX">20</i></incar>','PILOT_INCAR_DUPLICATE:EMAX'),
    ('>20.00000000<','>20.00000001<','PILOT_INCAR_ECHO:EMAX'),
    ('>-20.00000000<','>-19.99999999<','PILOT_INCAR_ECHO:EMIN'),
    ('>20.00000000<','>NaN<','INCAR_NUMBER'),
    ('>-20.00000000<','>-Infinity<','INCAR_NUMBER'),
    ('>accurate<','>Normal<','PILOT_INCAR_ECHO:PREC'),
    ('>accurate<','>Acc<','PILOT_INCAR_ECHO:PREC'),
    ('</incar>','<i name="NPAR">2</i></incar>','PILOT_INCAR_ECHO:NPAR'),
    ('</separator>','<i name="NPAR">8</i></separator>','PILOT_EFFECTIVE_METHOD:NPAR'),
    ('</separator>','<i name="NCORE">4</i></separator>','PILOT_PARALLEL_CONFLICT'),
    ('</separator>','<i name="KPAR">2</i></separator>','PILOT_PARALLEL_CONFLICT'),
    ('</separator>','<i name="NCORES_PER_BAND">4</i></separator>','PILOT_PARALLEL_CONFLICT'),
])
def test_reject_incompatible_xml(pilot,field_output,old,new,code):
    replace(field_output.root/'vasprun.xml',old,new)
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(field_output.root,field_output.plan,None,LAYOUT.encode())


@pytest.mark.parametrize('layout,code',[
    ('','PILOT_DISTRIBUTION_MISSING'),
    (LAYOUT.split(' distr:')[0],'PILOT_DISTRIBUTION_MISSING'),
    (LAYOUT.split('\n',1)[1],'PILOT_DISTRIBUTION_MISSING'),
    (LAYOUT.replace('32 total','64 total'),'PILOT_DISTRIBUTION:'),
    (LAYOUT.replace('32 cores','16 cores'),'PILOT_DISTRIBUTION:'),
    (LAYOUT.replace('1 groups','2 groups'),'PILOT_DISTRIBUTION:'),
    (LAYOUT.replace('8 cores','4 cores'),'PILOT_DISTRIBUTION:'),
    (LAYOUT.replace('4 groups','8 groups'),'PILOT_DISTRIBUTION:'),
    (LAYOUT+'distr: unknown\n','PILOT_DISTRIBUTION_FORMAT'),
    (LAYOUT+'NPAR = 8\n','PILOT_PARALLEL_CONFLICT'),
    (LAYOUT+'NCORE = 4\n','PILOT_PARALLEL_CONFLICT'),
    (LAYOUT+'KPAR = 2\n','PILOT_PARALLEL_CONFLICT'),
    (LAYOUT+'NPAR = 4; KPAR = 2\n','PILOT_PARALLEL_CONFLICT'),
])
def test_missing_npar_requires_runtime(pilot,field_output,layout,code):
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(field_output.root,field_output.plan,None,layout.encode())


def test_outcar_conflicts_cannot_be_overridden_by_joined_log(pilot,field_output):
    path = field_output.root/'OUTCAR'
    with path.open('a') as stream:
        stream.write(LAYOUT.replace('8 cores','4 cores'))
    with pytest.raises(InputError,match='PILOT_DISTRIBUTION:OUTCAR'):
        pilot.science.science_measurements(field_output.root,field_output.plan,None,LAYOUT.encode())


def test_invalid_prec_even_when_equal_and_original_duplicate(pilot):
    assert not pilot.science.output_equal('PREC','Unknown','Unknown')
    assert pilot.science.output_equal('PREC','Normal','NORMAL')
    with pytest.raises(InputError,match='INCAR_DUPLICATE:LASPH'):
        parse_incar(b'LASPH=.TRUE.\nLASPH=.TRUE.\n')


def test_xml_stream_limits_still_apply_to_logical_records(pilot,field_output):
    import pilot_xml
    path = field_output.root/'vasprun.xml'
    replace(path,LASPH,LASPH*20000)
    with pytest.raises(InputError,match='PILOT_XML_FIELDS'):
        pilot_xml.parse(path)


@pytest.mark.parametrize('name,value',[('NPAR',8),('NCORE',4),('KPAR',2)])
def test_requested_layout_must_match_runtime(pilot,field_output,name,value):
    root,plan = field_output.root,field_output.plan
    incar = root/'INCAR'
    if name=='NPAR':
        replace(incar,'NPAR=4','NPAR=8')
    else:
        with incar.open('a') as stream:
            stream.write(f'{name}={value}\n')
        replace(root/'vasprun.xml','</incar>',f'<i name="{name}">{value}</i></incar>')
    plan['inputs']['INCAR'] = inspect(incar)
    plan['protocol_incar'] = parse_incar(incar.read_bytes()).tags
    with pytest.raises(InputError,match='PILOT_PARALLEL_CONFLICT:INCAR/'+name):
        pilot.science.science_measurements(root,plan,None,LAYOUT.encode())


def test_outcar_lasph_conflict(pilot,field_output):
    replace(field_output.root/'OUTCAR','LASPH = T','LASPH = F')
    with pytest.raises(InputError,match='PILOT_LASPH_CONFLICT'):
        pilot.science.science_measurements(field_output.root,field_output.plan,None,LAYOUT.encode())

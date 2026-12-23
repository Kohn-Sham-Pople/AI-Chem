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
PREC_ECHO = '<i type="string" name="PREC">accurate</i>'
PREC_EFFECTIVE = '<i name="PREC" type="string">accura</i>'
PREC_OUT = ' PREC   = accura    normal or accurate (medium, high low for compatibility)'


@pytest.fixture
def field_output(outputs):
    root = outputs.root
    incar = root/'INCAR'
    with incar.open('a') as f:
        f.write('LASPH=.TRUE.\nEMAX=20.00\nEMIN=-20.00\nPREC=Accurate\nNPAR=4\nLDAUTYPE=2\n')
    outputs.plan['inputs']['INCAR'] = inspect(incar)
    outputs.plan['protocol_incar'] = parse_incar(incar.read_bytes()).tags
    xml = root/'vasprun.xml'
    extra = LASPH*2 + '<i name="EMAX">20.00000000</i><i name="EMIN">-20.00000000</i>'
    extra += PREC_ECHO+'<i name="LDAUTYPE">2</i>'
    effective = ('<i name="ISPIN">2</i><i name="LDAU">T</i><i name="LDAUTYPE">2</i>'
                 '<i name="EMAX">20.00000000</i><i name="EMIN">-20.00000000</i>')
    xml.write_text(xml.read_text().replace('</incar>',extra+'</incar>').replace(
        '</parameters>','<separator name="electronic">'+effective+PREC_EFFECTIVE+LASPH+'</separator></parameters>'))
    with (root/'OUTCAR').open('a') as f:
        f.write(PREC_OUT+'\n NGX = 64 NGY = 100 NGZ = 80\n NGXF = 128 NGYF = 200 NGZF = 160\n')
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
    assert review['prec']['outcar']==[dict(raw='accura',normalized='Accurate')]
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
    assert not pilot.science.output_equal('PREC','accura','accura')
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


EXTENDED = '5.4.4.18Apr17-6-g9f103f2a35'
HEADER = 'vasp.'+EXTENDED+' (build Feb 12 2018 13:42:06) complex'
INLINE = """running on   32 total cores
distrk:  each k-point on   32 cores,    1 groups
distr:  one band on NCORES_PER_BAND=   8 cores,    4 groups
"""


def add_40058_scf(outputs):
    """Synthetic intermediate steps with the reported final DAV and timing values."""
    path = outputs.root/'vasprun.xml'
    raw = path.read_text().replace('>-2<','>-430.08289518<')
    start,mid = raw.split('<scstep>')
    step,end = mid.split('</scstep>')
    path.write_text(start+('<scstep>'+step+'</scstep>')*27+
                    '<projected><array><set><r>1 2</r></set></array></projected>'+end)
    out = outputs.root/'OUTCAR'
    out.write_text(out.read_text().replace('= -2 eV','= -430.08289518 eV').replace('500','61893.381'))
    (outputs.root/'OSZICAR').write_text(
        '  N   E dE d eps ncg rms\n'+''.join(
        f'DAV: {i:3}    -0.430082895180E+03   -0.50537E-06   -0.19247E-06  1600 0.01\n'
        for i in range(1,28))+'  1 F= -.43008290E+03 E0= -.43008290E+03  d E =-.430083E+03  mag=     8.0000\n')


@pytest.fixture
def extended_output(field_output):
    # Keep the duplicate LASPH, case/decimal differences and omitted NPAR.
    root = field_output.root
    replace(root/'vasprun.xml','<i name="version">5.4.4</i>',"""
<i name="program" type="string">vasp </i>
<i name="version" type="string">5.4.4.18Apr17-6-g9f103f2a35  </i>
<i name="subversion" type="string">(build Feb 12 2018 13:42:06) complex            parallel </i>
<i name="platform" type="string">LinuxIFC </i>""")
    replace(root/'OUTCAR','vasp.5.4.4\n','  '+HEADER+'  \n'+INLINE)
    replace(root/'OUTCAR',' NCORES_PER_BAND = 8\n','')
    add_40058_scf(field_output)
    return field_output


@pytest.mark.parametrize('joined',[None,LAYOUT.encode(),INLINE.encode()])
def test_40058_combined_format(pilot,extended_output,joined):
    root,plan = extended_output.root,extended_output.plan
    before = {p:inspect(p) for p in root.iterdir()}
    result = pilot.science.science_measurements(root,plan,None,joined)
    assert result['vasp_version']==EXTENDED
    assert result['xml_generator']['version']==EXTENDED+'  '
    assert result['xml_generator']['subversion'].strip().endswith('parallel')
    assert result['outcar_header']==HEADER
    assert PREC_OUT in (root/'OUTCAR').read_text().splitlines()
    assert result['elapsed_seconds']=='61893.381' and result['iterations']==27
    assert result['final_iteration_energy_eV']=='-0.430082895180E+03'
    assert (result['scf_delta_e'],result['scf_delta_eps'])==('-0.50537E-06','-0.19247E-06')
    assert result['magnetization']==['8.0000']
    assert result['prec']==dict(incar=dict(raw='Accurate',normalized='Accurate'),
                                xml_incar=dict(raw='accurate',normalized='Accurate'),
                                xml_parameters=[dict(raw='accura',normalized='Accurate')],
                                outcar=[dict(raw='accura',normalized='Accurate')])
    assert result['effective_echoes']['PREC']==['accura']
    assert result['lasph']['count']==2 and result['incar_consistent']
    layout = result['parallelization']
    assert layout['npar_xml_incar'] is None and layout['npar_verification']=='EFFECTIVE_RUNTIME'
    assert (layout['npar'],layout['ncore'],layout['kpar'])==(4,8,1)
    assert 'OUTCAR' in layout['complete_sources']
    assert before=={p:inspect(p) for p in root.iterdir()}


@pytest.mark.parametrize('line',[
    ' PREC = accura',
    '\tPREC=accura\tnormal  or\taccurate ( medium,  high low for compatibility ) ',
])
def test_outcar_prec_known_layouts(pilot,extended_output,line):
    replace(extended_output.root/'OUTCAR',PREC_OUT,line)
    result = pilot.science.science_measurements(extended_output.root,extended_output.plan,None)
    assert result['prec']['outcar']==[dict(raw='accura',normalized='Accurate')]


def test_prec_preserves_full_spelling_and_repeated_effective_values(pilot,extended_output):
    root = extended_output.root
    replace(root/'vasprun.xml',PREC_EFFECTIVE,PREC_EFFECTIVE.replace('accura','  ACCURATE ')+PREC_EFFECTIVE)
    replace(root/'OUTCAR',PREC_OUT,' PREC = Accurate  precision of the calculation\n'+PREC_OUT)
    prec = pilot.science.science_measurements(root,extended_output.plan,None)['prec']
    assert prec['xml_parameters']==[dict(raw=v,normalized='Accurate') for v in ('  ACCURATE ','accura')]
    assert prec['outcar']==[dict(raw=v,normalized='Accurate') for v in ('Accurate','accura')]


@pytest.mark.parametrize('file,old,new,code',[
    ('vasprun.xml',PREC_ECHO,'','PILOT_INCAR_ECHO:PREC'),
    ('vasprun.xml',PREC_ECHO,PREC_ECHO.replace('accurate','accura'),'PILOT_INCAR_ECHO:PREC'),
    ('vasprun.xml',PREC_EFFECTIVE,'','PILOT_EFFECTIVE_METHOD:PREC'),
    ('vasprun.xml',PREC_EFFECTIVE,PREC_EFFECTIVE.replace('string','int'),'PILOT_PREC_TYPE'),
    ('vasprun.xml',PREC_EFFECTIVE,'<v name="PREC">accura</v>','PILOT_PREC_TYPE'),
    ('vasprun.xml',PREC_EFFECTIVE,PREC_EFFECTIVE+'<i name="PREC">Normal</i>','PILOT_EFFECTIVE_METHOD:PREC'),
    ('OUTCAR',PREC_OUT,'','PILOT_OUTCAR_PREC_MISSING'),
    ('OUTCAR',PREC_OUT,' PRECFOCK = accura','PILOT_OUTCAR_PREC_MISSING'),
    ('OUTCAR',PREC_OUT,PREC_OUT+'\n PREC = Normal','PILOT_OUTCAR_METHOD:PREC'),
    ('OUTCAR',PREC_OUT,PREC_OUT+'\n PREC : accura','PILOT_OUTCAR_PREC_FORMAT'),
    ('OUTCAR',PREC_OUT,PREC_OUT+' Normal','PILOT_OUTCAR_PREC_FORMAT'),
    ('OUTCAR',PREC_OUT,' PREC = ','PILOT_OUTCAR_PREC_FORMAT'),
    ('OUTCAR',PREC_OUT,PREC_OUT.replace('high low','high, low'),'PILOT_OUTCAR_PREC_FORMAT'),
    ('OUTCAR',PREC_OUT,PREC_OUT[:-1],'PILOT_OUTCAR_PREC_FORMAT'),
    ('OUTCAR',PREC_OUT,' PREC = accura unknown description','PILOT_OUTCAR_PREC_FORMAT'),
    ('OUTCAR',PREC_OUT,PREC_OUT.replace('accura','normal',1),'PILOT_OUTCAR_METHOD:PREC'),
])
def test_prec_requires_independent_records_despite_fft_grids(pilot,extended_output,file,old,new,code):
    replace(extended_output.root/file,old,new)
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None)


@pytest.mark.parametrize('value',['Normal','Acc','accur','accurat','accurateX','accura.'])
@pytest.mark.parametrize('file,code',[('vasprun.xml','PILOT_EFFECTIVE_METHOD:PREC'),('OUTCAR','PILOT_OUTCAR')])
def test_prec_effective_alias_is_exact(pilot,extended_output,file,code,value):
    record = PREC_EFFECTIVE if file=='vasprun.xml' else PREC_OUT
    replace(extended_output.root/file,record,record.replace('accura',value,1))
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None)


@pytest.mark.parametrize('setting,code',[
    ('PREC=accura','PILOT_INCAR_ECHO:PREC'),('','PILOT_METHOD:PREC')])
def test_prec_requires_full_original_setting(pilot,extended_output,setting,code):
    root,plan = extended_output.root,extended_output.plan
    replace(root/'INCAR','PREC=Accurate',setting)
    plan['inputs']['INCAR'] = inspect(root/'INCAR')
    plan['protocol_incar'] = parse_incar((root/'INCAR').read_bytes()).tags
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(root,plan,None)


def test_normal_with_same_fft_ratio_is_still_normal(pilot,extended_output):
    root,plan = extended_output.root,extended_output.plan
    replace(root/'INCAR','PREC=Accurate','PREC=Normal')
    plan['inputs']['INCAR'] = inspect(root/'INCAR')
    plan['protocol_incar'] = parse_incar((root/'INCAR').read_bytes()).tags
    replace(root/'vasprun.xml','>accurate<','>normal<')
    with pytest.raises(InputError,match='PILOT_EFFECTIVE_METHOD:PREC'):
        pilot.science.science_measurements(root,plan,None)
    replace(root/'vasprun.xml','>accura<','>normal<')
    with pytest.raises(InputError,match='PILOT_OUTCAR_METHOD:PREC'):
        pilot.science.science_measurements(root,plan,None)
    replace(root/'OUTCAR',PREC_OUT,' PREC = normal')
    result = pilot.science.science_measurements(root,plan,None)
    assert result['prec']['outcar']==[dict(raw='normal',normalized='Normal')]


@pytest.mark.parametrize('file,old,new,code',[
    ('vasprun.xml',EXTENDED,'5.4.4','PILOT_VERSION_MISMATCH'),
    ('OUTCAR',EXTENDED,'5.4.4','PILOT_VERSION_MISMATCH'),
    ('vasprun.xml',EXTENDED,EXTENDED+'-dirty','PILOT_VERSION'),
    ('vasprun.xml',EXTENDED,'5.4.4.18Apr17','PILOT_VERSION'),
    ('vasprun.xml',EXTENDED,'5.4.4 '+EXTENDED,'PILOT_VERSION'),
    ('vasprun.xml',EXTENDED,'','PILOT_VERSION'),
    ('vasprun.xml','</generator>','<i name="version">5.4.4</i></generator>','PILOT_XML_DUPLICATE'),
    ('vasprun.xml','name="version" type="string"','name="version" type="int"','PILOT_GENERATOR_FIELD'),
    ('vasprun.xml','>vasp </i>','>other </i>','PILOT_PROGRAM'),
    ('OUTCAR',EXTENDED,EXTENDED+'0','PILOT_OUTCAR_VERSION'),
    ('OUTCAR',EXTENDED,'5.4.4.test','PILOT_OUTCAR_VERSION'),
    ('OUTCAR',EXTENDED,'5.4.40','PILOT_OUTCAR_VERSION'),
    ('OUTCAR',HEADER,'','PILOT_OUTCAR_VERSION'),
    ('OUTCAR',HEADER,HEADER+' vasp.5.4.4','PILOT_OUTCAR_VERSION'),
    ('OUTCAR',HEADER,HEADER+'\nvasp.5.4.4','PILOT_OUTCAR_VERSION'),
    ('OUTCAR',HEADER,HEADER+'\n'+HEADER,'PILOT_OUTCAR_VERSION'),
])
def test_unsupported_or_ambiguous_version(pilot,extended_output,file,old,new,code):
    replace(extended_output.root/file,old,new)
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None)


@pytest.mark.parametrize('old,new,code',[
    ('NCORES_PER_BAND=','NCORE_PER_BAND=','PILOT_DISTRIBUTION_FORMAT'),
    ('NCORES_PER_BAND=','NCORES_PER_KPOINT=','PILOT_DISTRIBUTION_FORMAT'),
    ('NCORES_PER_BAND=','NCORES_PER_BAND','PILOT_DISTRIBUTION_FORMAT'),
    ('NCORES_PER_BAND=','NCORES_PER_BAND==','PILOT_DISTRIBUTION_FORMAT'),
    ('distr:','distr=','PILOT_DISTRIBUTION_FORMAT'),
    ('distr:','distrx:','PILOT_DISTRIBUTION_FORMAT'),
    ('distrk:','distrkk:','PILOT_DISTRIBUTION_FORMAT'),
    ('32 total','16 total','PILOT_DISTRIBUTION:'),
    ('32 cores','16 cores','PILOT_DISTRIBUTION:'),
    ('1 groups','2 groups','PILOT_DISTRIBUTION:'),
    ('8 cores','4 cores','PILOT_DISTRIBUTION:'),
    ('4 groups','8 groups','PILOT_DISTRIBUTION:'),
])
def test_bad_inline_even_with_valid_source(pilot,extended_output,old,new,code):
    replace(extended_output.root/'OUTCAR',old,new)
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None,LAYOUT.encode())


@pytest.mark.parametrize('location',['OUTCAR','joined.log'])
def test_conflicting_repeated_inline(pilot,extended_output,location):
    conflict = INLINE.replace('8 cores','16 cores')
    if location=='OUTCAR':
        with (extended_output.root/'OUTCAR').open('a') as f:
            f.write(conflict)
    with pytest.raises(InputError,match='PILOT_DISTRIBUTION:'+location+'/ranks_per_band'):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None,
                                           conflict.encode() if location=='joined.log' else None)


def test_split_layout_does_not_establish_npar(pilot,extended_output):
    head,band = INLINE.split('distr:')
    replace(extended_output.root/'OUTCAR',INLINE,head)
    with pytest.raises(InputError,match='PILOT_DISTRIBUTION_MISSING'):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None,
                                           ('distr:'+band).encode())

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
    out.write_text(out.read_text().replace('= -2','= -430.08289518').replace('500','61893.381'))
    (outputs.root/'OSZICAR').write_text(
        '  N   E dE d eps ncg rms\n'+''.join(
        f'DAV: {i:3}    -0.430082895180E+03   -0.50537E-06   -0.19247E-06  1600 0.01\n'
        for i in range(1,27))+
        'DAV:  27    -0.430082895180E+03   -0.50537E-06   -0.19247E-06 56124   0.451E-03\n'
        '1 F= -.43008290E+03 E0= -.43008290E+03  d E =0.000000E+00  mag=     8.0000\n')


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
    xml = root/'vasprun.xml'
    electronic,calculation = xml.read_text().rsplit('</scstep>',1)
    xml.write_text(electronic+'</scstep>'+calculation.replace(
        '<i name="e_0_energy">-430.08289518</i>', '<i name="e_0_energy">0.00000000</i>'))
    # Correction controls are synthetic positive evidence, not site observations.
    replace(xml,'</parameters>','<i name="ISMEAR" type="int">-5</i><i name="SIGMA">0.20000000</i>'
            '<i name="PSTRESS">0.00000000</i><i name="IVDW" type="int">0</i>'
            '<i name="LUSE_VDW" type="logical">F</i></parameters>')
    return field_output


@pytest.mark.parametrize('joined',[None,LAYOUT.encode(),INLINE.encode()])
def test_40058_combined_format(pilot,extended_output,joined):
    root,plan = extended_output.root,extended_output.plan
    before = {p:inspect(p) for p in root.iterdir()}
    result = pilot.science.science_measurements(root,plan,None,joined)
    assert result['energy_interpretation']['name']=='VASP_544_STATIC_ZERO_ENTROPY'
    observed = result['energy_interpretation']['method']['ivdw']
    assert observed['source']=='OBSERVED' and observed['raw']['IVDW']['xml_parameters']==['0']
    physical = dict.fromkeys(('e_fr_energy','e_0_energy','e_wo_entrp'),'-430.08289518')
    assert result['energies_eV']==physical
    assert result['xml_calculation_eV']==dict(physical,e_0_energy='0.00000000')
    assert result['final_scf_eV']==dict(physical,eentropy='0.00000000')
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


def test_named_energy_layout_keeps_physical_fields(pilot,outputs):
    result = pilot.science.science_measurements(outputs.root,outputs.plan,None)
    assert result['energy_interpretation']['name']=='XML_NAMED_FIELDS'
    assert result['energies_eV']==result['xml_calculation_eV']


@pytest.mark.parametrize('source,key,replacement,code',[
    ('scf','e_fr_energy','-430.08289519','PILOT_TOTAL_ENERGY'),
    ('scf','e_wo_entrp','-430.08289519','PILOT_WITHOUT_ENTROPY'),
    ('scf','e_0_energy','-430.08289519','PILOT_ZERO_ENERGY'),
    ('scf','eentropy','0.00000001','PILOT_ENTROPY'),
    ('scf','eentropy',None,'PILOT_ENTROPY_MISSING'),
    ('calc','e_fr_energy','-430.08289519','PILOT_TOTAL_ENERGY'),
    ('calc','e_wo_entrp','-430.08289519','PILOT_LEGACY_ENERGY'),
    ('calc','e_0_energy','0.00000001','PILOT_ZERO_ENERGY'),
    ('calc','e_0_energy',None,'PILOT_ENERGY'),
    ('calc','e_wo_entrp','Infinity','INCAR_NUMBER'),
    ('calc','e_0_energy','NaN','INCAR_NUMBER'),
    ('calc','e_fr_energy','0x1','INCAR_NUMBER'),
])
def test_energy_xml_records_independently_bound(pilot,extended_output,source,key,replacement,code):
    xml = extended_output.root/'vasprun.xml'
    prefix,tail = xml.read_text().rsplit('<scstep>',1)
    records = tail.split('</scstep>')
    index = 0 if source=='scf' else 1
    old = '0.00000000' if key=='eentropy' or (source=='calc' and key=='e_0_energy') else '-430.08289518'
    record = f'<i name="{key}">{old}</i>'
    assert record in records[index]
    records[index] = records[index].replace(record,record.replace(old,replacement) if replacement else '')
    xml.write_text(prefix+'<scstep>'+'</scstep>'.join(records))
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None)


@pytest.mark.parametrize('file,old,new,code',[
    ('OUTCAR','TOTEN = -430.08289518','TOTEN = -430.08289519','PILOT_TOTAL_ENERGY'),
    ('OUTCAR','entropy = -430.08289518','entropy = -430.08289519','PILOT_WITHOUT_ENTROPY'),
    ('OUTCAR','sigma->0) = -430.08289518','sigma->0) = -430.08289519','PILOT_ZERO_ENERGY'),
    ('OUTCAR','EENTRO = 0.00000000','EENTRO = -0.001','PILOT_ENTROPY'),
    ('OUTCAR','entropy T*S EENTRO = 0.00000000','','PILOT_OUTCAR_ENERGY'),
    ('OUTCAR','energy(sigma->0) = -430.08289518','','PILOT_OUTCAR_ENERGY'),
    ('OUTCAR','EENTRO = 0.00000000','EENTRO = *****','INCAR_NUMBER'),
    ('OUTCAR','TOTEN = -430.08289518','TOTEN = NaN','PILOT_FATAL'),
    ('OUTCAR','energy without entropy','energy without entropy bogus','PILOT_OUTCAR_ENERGY_FORMAT'),
    ('OSZICAR','DAV:  27    -0.430082895180E+03','DAV:  27    -0.430082895190E+03','PILOT_TOTAL_ENERGY'),
    ('OSZICAR','F= -.43008290E+03','F= -.43008289E+03','PILOT_TOTAL_ENERGY'),
    ('OSZICAR','E0= -.43008290E+03','E0= -.43008289E+03','PILOT_ZERO_ENERGY'),
    ('OSZICAR','E0= -.43008290E+03','','PILOT_MAGNETISM'),
])
def test_legacy_independent_energy_sources(pilot,extended_output,file,old,new,code):
    replace(extended_output.root/file,old,new)
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None)


METHOD_RECORDS = {
    'ISMEAR': ('<i name="ISMEAR" type="int">-5</i>','0'),
    'SIGMA': ('<i name="SIGMA">0.20000000</i>','0.1'),
    'PSTRESS': ('<i name="PSTRESS">0.00000000</i>','1'),
    'IVDW': ('<i name="IVDW" type="int">0</i>','12'),
    'LUSE_VDW': ('<i name="LUSE_VDW" type="logical">F</i>','T'),
}


@pytest.mark.parametrize('key',METHOD_RECORDS)
@pytest.mark.parametrize('missing',[True,False])
def test_legacy_requires_positive_effective_method(pilot,extended_output,key,missing):
    record,bad = METHOD_RECORDS[key]
    replacement = '' if missing else record.split('>')[0]+'>'+bad+'</i>'
    replace(extended_output.root/'vasprun.xml',record,replacement)
    code = ('PILOT_ENERGY_METHOD_MISSING' if missing else 'PILOT_ENERGY_METHOD')+':'+key
    if missing and key=='IVDW':
        code = 'PILOT_IVDW_DEFAULT_SCOPE'  # no Open-D candidate identity in this fixture
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(extended_output.root,extended_output.plan,None)


def test_legacy_accepts_explicit_outcar_method_and_rejects_conflicts(pilot,extended_output):
    root = extended_output.root
    for record,_ in METHOD_RECORDS.values():
        replace(root/'vasprun.xml',record,'')
    with (root/'OUTCAR').open('a') as stream:
        stream.write(' ISMEAR = -5; SIGMA = 0.20\n PSTRESS = 0.00\n IVDW = 0\n LUSE_VDW = F\n')
    result = pilot.science.science_measurements(root,extended_output.plan,None)
    assert result['energy_interpretation']['method']['outcar']['SIGMA']==['0.20']
    replace(root/'vasprun.xml','</parameters>','<i name="IVDW">12</i></parameters>')
    with pytest.raises(InputError,match='PILOT_ENERGY_METHOD:IVDW'):
        pilot.science.science_measurements(root,extended_output.plan,None)


def test_legacy_rejects_matching_nonzero_entropy(pilot,extended_output):
    root = extended_output.root
    replace(root/'OUTCAR','EENTRO = 0.00000000','EENTRO = 0.00000001')
    xml = root/'vasprun.xml'
    xml.write_text(xml.read_text().replace('name="eentropy">0.00000000','name="eentropy">0.00000001'))
    with pytest.raises(InputError,match='PILOT_LEGACY_ENTROPY'):
        pilot.science.science_measurements(root,extended_output.plan,None)


def test_final_iteration_cannot_borrow_previous_entropy(pilot,extended_output):
    root = extended_output.root
    replace(root/'OUTCAR','entropy T*S EENTRO = 0.00000000',
            'Iteration    1(  26)\nentropy T*S EENTRO = 0.00000000\nIteration    1(  27)')
    with pytest.raises(InputError,match='PILOT_OUTCAR_ENERGY'):
        pilot.science.science_measurements(root,extended_output.plan,None)


def test_repeated_static_summary_must_agree(pilot,extended_output):
    root = extended_output.root
    with (root/'OUTCAR').open('a') as stream:
        stream.write(' free energy TOTEN = -430.08289518 eV\n'
                     ' energy  without entropy= -430.08289518  energy(sigma->0) = -430.08289518\n')
    result = pilot.science.science_measurements(root,extended_output.plan,None)
    assert len(result['printed_energies_eV']['outcar_records']['zero'])==2
    replace(root/'OUTCAR','without entropy= -430.08289518','without entropy= -430.08289519')
    with pytest.raises(InputError,match='PILOT_OUTCAR_ENERGY'):
        pilot.science.science_measurements(root,extended_output.plan,None)


@pytest.fixture
def job40058(extended_output):
    """Reported effective settings, without a synthetic IVDW or LVDW echo."""
    root,plan = extended_output.root,extended_output.plan
    plan.update(mode='node134_open_d_candidate_v1',
                identity=dict(calculation_id='ac13_d_fm01',stage_id='s01_e6'))
    replace(root/'vasprun.xml',METHOD_RECORDS['IVDW'][0],'')
    with (root/'OUTCAR').open('a') as stream:
        stream.write(' PSTRESS = 0.0\n ISMEAR = -5; SIGMA = 0.20\n')
    return extended_output


@pytest.mark.parametrize('version',[EXTENDED,'5.4.4'])
def test_documented_default_preserves_missing_raw_evidence(pilot,job40058,version):
    root,plan = job40058.root,job40058.plan
    for name in ('OUTCAR','vasprun.xml'):
        replace(root/name,EXTENDED,version)
    before = {path:inspect(path) for path in root.iterdir()}
    result = pilot.science.science_measurements(root,plan,None)
    interpretation = result['energy_interpretation']
    assert interpretation['name']=='VASP_544_STATIC_ZERO_ENTROPY'
    method = interpretation['method']
    assert method['outcar']==dict(PSTRESS=['0.0'],ISMEAR=['-5'],SIGMA=['0.20'])
    assert method['xml_parameters']==dict(ISMEAR=['-5'],SIGMA=['0.20000000'],
                                          PSTRESS=['0.00000000'],LUSE_VDW=['F'])
    resolution = method['ivdw']
    assert resolution['source']=='DOCUMENTED_DEFAULT' and resolution['value']==0
    assert resolution['basis']['version']==version
    assert resolution['basis']['incar_sha256']==before[root/'INCAR']['sha256']
    assert resolution['basis']['reference']=='https://vasp.at/wiki/IVDW'
    for key in ('IVDW','LVDW'):
        assert resolution['raw'][key]==dict(incar=None,xml_incar=None,xml_parameters=[],outcar=[])
        assert key not in result['effective_echoes']
    assert result['energies_eV']['e_0_energy']=='-430.08289518'
    assert result['xml_calculation_eV']['e_0_energy']=='0.00000000'
    assert before=={path:inspect(path) for path in root.iterdir()}


def test_explicit_outcar_zero_distinct_from_default(pilot,job40058):
    root = job40058.root
    with (root/'OUTCAR').open('a') as stream:
        stream.write(' IVDW = 0; LVDW = F\n Edisp = 0.00000000 eV\n')
    rule = pilot.science.science_measurements(root,job40058.plan,None)['energy_interpretation']
    resolved = rule['method']['ivdw']
    assert resolved['source']=='OBSERVED' and 'basis' not in resolved
    assert resolved['raw']['IVDW']['outcar']==['0']
    assert resolved['raw']['IVDW']['xml_parameters']==[]
    assert rule['dispersion_energy_records']==[dict(source='OUTCAR',field='Edisp',raw='0.00000000')]


@pytest.mark.parametrize('key,value',[('IVDW','12'),('LVDW','T'),('LUSE_VDW','.TRUE.')])
@pytest.mark.parametrize('where',['input','xml_incar','xml_parameters','outcar'])
def test_enabled_dispersion_cannot_be_defaulted(pilot,job40058,key,value,where):
    root,plan = job40058.root,job40058.plan
    if where=='input':
        with (root/'INCAR').open('a') as stream:
            stream.write(f'{key}={value}\n')
        plan['inputs']['INCAR'] = inspect(root/'INCAR')
        plan['protocol_incar'] = parse_incar((root/'INCAR').read_bytes()).tags
        # A missing XML INCAR echo must not hide a real assignment.
        code = 'PILOT_INCAR_ECHO:'
    elif where=='outcar':
        with (root/'OUTCAR').open('a') as stream:
            stream.write(f' ENCUT = 520; {key} = {value}\n')
        code = 'PILOT_ENERGY_METHOD:'
    else:
        end = '</incar>' if where=='xml_incar' else '</parameters>'
        replace(root/'vasprun.xml',end,f'<i name="{key}">{value}</i>'+end)
        code = 'PILOT_ENERGY_METHOD:'
    with pytest.raises(InputError,match=code+key):
        pilot.science.science_measurements(root,plan,None)


@pytest.mark.parametrize('key',['PSTRESS','LUSE_VDW','ISMEAR','SIGMA'])
def test_ivdw_default_requires_other_effective_controls(pilot,job40058,key):
    root = job40058.root
    replace(root/'vasprun.xml',METHOD_RECORDS[key][0],'')
    replace(root/'OUTCAR',' PSTRESS = 0.0\n ISMEAR = -5; SIGMA = 0.20\n','')
    with pytest.raises(InputError,match='PILOT_ENERGY_METHOD_MISSING:'+key):
        pilot.science.science_measurements(root,job40058.plan,None)


@pytest.mark.parametrize('row,code',[
    ('IVDW : 0','PILOT_ENERGY_METHOD_FORMAT'),
    ('ISMEAR = -5; IVDW : 12','PILOT_ENERGY_METHOD_FORMAT'),
    ('IVDW = 0; IVDW = 1','PILOT_ENERGY_METHOD:IVDW'),
    ('ISMEAR = -5 SIGMA = 0.201','PILOT_ENERGY_METHOD:SIGMA'),
    ('PSTRESS = 0.1','PILOT_ENERGY_METHOD:PSTRESS'),
    ('ISMEAR = 0','PILOT_ENERGY_METHOD:ISMEAR'),
    ('Edisp = -0.00000001 eV','PILOT_DISPERSION_ENERGY'),
    ('EvdW = 1E-08','PILOT_DISPERSION_ENERGY'),
    ('dispersion energy = ****','INCAR_NUMBER'),
    ('Edisp = ','PILOT_DISPERSION_ENERGY_FORMAT'),
    ('EENTRO = 0.00000000','PILOT_OUTCAR_ENERGY'),
])
def test_default_rejects_contradictory_outcar(pilot,job40058,row,code):
    with (job40058.root/'OUTCAR').open('a') as stream:
        stream.write(row+'\n')
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(job40058.root,job40058.plan,None)


@pytest.mark.parametrize('closing',['</energy>','</energy><varray','</parameters>','</incar>'])
def test_default_rejects_xml_dispersion_energy(pilot,job40058,closing):
    replace(job40058.root/'vasprun.xml',closing,'<i name="e_disp">-0.00000001</i>'+closing)
    with pytest.raises(InputError,match='PILOT_DISPERSION_ENERGY'):
        pilot.science.science_measurements(job40058.root,job40058.plan,None)


@pytest.mark.parametrize('fault,code',[
    ('unbound','PILOT_INCAR_PIN'),('changed','SOURCE_CHANGED'),('protocol','PILOT_METHOD'),
    ('stage','PILOT_IVDW_DEFAULT_SCOPE'),('nonstatic','PILOT_METHOD'),
    ('version','PILOT_VERSION'),('echo_only','PILOT_ENERGY_METHOD_MISSING:IVDW'),
    ('energy','PILOT_ZERO_ENERGY'),
])
def test_default_requires_pinned_static_protocol_and_energy(pilot,job40058,fault,code):
    root,plan = job40058.root,job40058.plan
    if fault=='unbound':
        del plan['inputs']['INCAR']
    elif fault=='changed':
        with (root/'INCAR').open('a') as stream:
            stream.write('# changed bytes\n')
    elif fault=='protocol':
        plan['protocol_incar']['IVDW']='12'
    elif fault=='stage':
        plan['identity']['stage_id']='other'
    elif fault=='nonstatic':
        replace(root/'INCAR','NSW=0','NSW=1')
        plan['inputs']['INCAR'] = inspect(root/'INCAR')
        plan['protocol_incar']['NSW']='1'
    elif fault=='version':
        replace(root/'vasprun.xml',EXTENDED,'5.4.5')
    elif fault=='echo_only':
        replace(root/'vasprun.xml','</incar>','<i name="IVDW">0</i></incar>')
    else:
        replace(root/'OSZICAR','E0= -.43008290E+03','E0= 0.00000000')
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(root,plan,None)


def test_warning_text_cannot_supply_missing_vdw_setting(pilot,job40058):
    root = job40058.root
    replace(root/'vasprun.xml',METHOD_RECORDS['LUSE_VDW'][0],'')
    with (root/'OUTCAR').open('a') as stream:
        stream.write(' | example: LUSE_VDW = F |\n')
    with pytest.raises(InputError,match='PILOT_ENERGY_METHOD_MISSING:LUSE_VDW'):
        pilot.science.science_measurements(root,job40058.plan,None)

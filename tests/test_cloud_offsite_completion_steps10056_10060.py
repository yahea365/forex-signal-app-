from __future__ import annotations
import importlib.util, json, sqlite3, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

def load(name):
    path=ROOT/'scripts'/name
    spec=importlib.util.spec_from_file_location('test_'+name.replace('.','_'),path)
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def make_backup(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    p=tmp_path/'fx-app-20261206T021700Z.sqlite3'
    with sqlite3.connect(p) as con:
        con.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)')
        con.execute('INSERT INTO sample(value) VALUES (\'ok\')')
    manifest=load('cloud_backup_manifest.py'); manifest.create(p)
    return p

def test_offsite_remote_validation_rejects_traversal_and_invalid_alias():
    m=load('cloud_offsite_backup.py')
    for value in ('../bucket/path','remote:../escape','https://bad/path','remote:bucket/../../x'):
        try: m.validate_remote(value)
        except ValueError: pass
        else: raise AssertionError(value)
    assert m.validate_remote('vault:fx-prod/db') == 'vault:fx-prod/db'

def test_offsite_publish_checks_remote_bytes_and_manifest(tmp_path):
    m=load('cloud_offsite_backup.py'); backup=make_backup(tmp_path)
    manifest=json.loads(backup.with_name(backup.name+'.manifest.json').read_text())
    calls=[]
    def runner(args):
        calls.append(args)
        if args[0]=='cat': return subprocess.CompletedProcess(args,0,json.dumps(manifest),'')
        return subprocess.CompletedProcess(args,0,'','')
    result=m.publish(backup,'vault:fx-prod',runner=runner)
    assert result['status']=='OFFSITE_BACKUP_VERIFIED'
    assert result['remote_bytes_verified'] and result['manifest_verified']
    assert any(x[0]=='check' and '--download' in x for x in calls)
    assert result['orders_sent']==0 and result['deployment_allowed'] is False

def test_offsite_restore_downloads_and_verifies_without_touching_live_db(tmp_path):
    m=load('cloud_offsite_backup.py'); source=make_backup(tmp_path/'src'); remote_files={
      source.name:source.read_bytes(), source.name+'.manifest.json':source.with_name(source.name+'.manifest.json').read_bytes()}
    target=tmp_path/'restore'
    def runner(args):
        if args[0]=='copyto':
            src,dst=args[1],Path(args[2])
            name=src.rsplit('/',1)[-1]
            dst.parent.mkdir(parents=True,exist_ok=True); dst.write_bytes(remote_files[name])
        return subprocess.CompletedProcess(args,0,'','')
    result=m.restore('vault:fx-prod',source.name,target,runner=runner)
    assert result['status']=='OFFSITE_RESTORE_VERIFIED'
    assert result['production_database_modified'] is False
    assert (target/source.name).is_file()

def test_offsite_evidence_bundle_rejects_mismatch_and_builds_redacted_hash(tmp_path):
    m=load('cloud_offsite_evidence.py')
    b=tmp_path/'b.json'; r=tmp_path/'r.json'; out=tmp_path/'bundle.json'
    b.write_text(json.dumps({'status':'OFFSITE_BACKUP_VERIFIED','backup':'fx-app-20261206T021700Z.sqlite3','sha256':'abc','bytes':99,'remote_bytes_verified':True,'manifest_verified':True}))
    r.write_text(json.dumps({'status':'OFFSITE_RESTORE_VERIFIED','backup':'fx-app-20261206T021700Z.sqlite3','manifest_verified':True,'production_database_modified':False,'sqlite_integrity':'ok'}))
    result=m.build(b,r,out); doc=json.loads(out.read_text())
    assert result['status']=='OFFSITE_DR_EVIDENCE_READY'
    assert doc['remote_target_redacted'] and doc['secrets_values_exposed'] is False
    assert len(doc['evidence_sha256'])==64

def test_final_gate_fails_closed_without_external_and_owner_proof():
    m=load('cloud_final_acceptance_gate.py')
    result=m.evaluate({})
    assert result['status']=='BLOCKED'
    assert 'offsite_dr_evidence_present' in result['blockers']
    assert result['deployment_allowed'] is False and result['orders_sent']==0

def test_final_gate_accepts_valid_hash_but_never_enables_deployment():
    m=load('cloud_final_acceptance_gate.py')
    from datetime import datetime, timezone
    import hashlib
    dr={'format':'fx-offsite-dr-evidence-v1','created_at':datetime.now(timezone.utc).isoformat(),
        'backup':{'status':'OFFSITE_BACKUP_VERIFIED','backup':'fx-app-20261206T021700Z.sqlite3','sha256':'a'*64,'bytes':4096,'remote_bytes_verified':True,'manifest_verified':True},
        'restore':{'status':'OFFSITE_RESTORE_VERIFIED','backup':'fx-app-20261206T021700Z.sqlite3','manifest_verified':True,'production_database_modified':False},'remote_target_redacted':True,'secrets_values_exposed':False}
    raw=json.dumps(dr,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); dr['evidence_sha256']=hashlib.sha256(raw).hexdigest()
    result=m.evaluate({'offsite_dr_evidence':dr,'external_staging_passed':True,'monitoring_alerts_configured':True,'owner_approval':True})
    assert result['status']=='READY_FOR_OWNER_REVIEW'
    assert result['deployment_allowed'] is False and result['execution_enabled'] is False and result['orders_sent']==0


def test_offsite_receipt_contains_only_redacted_backup_metadata(tmp_path):
    backup=make_backup(tmp_path)
    module=load('cloud_offsite_receipt.py')
    out=tmp_path/'receipt.json'
    result=module.write('backup',backup,out)
    doc=json.loads(out.read_text())
    assert result['ok'] is True
    assert doc['remote_target_redacted'] is True
    assert doc['secrets_values_exposed'] is False
    assert 'remote_target' not in doc

def test_offsite_backup_restore_evidence_and_final_gate_end_to_end(tmp_path):
    import hashlib
    backup_module=load('cloud_offsite_backup.py')
    receipt_module=load('cloud_offsite_receipt.py')
    evidence_module=load('cloud_offsite_evidence.py')
    gate_module=load('cloud_final_acceptance_gate.py')
    source=make_backup(tmp_path/'live')
    remote_store={}
    def remote_runner(args):
        if args[0]=='copyto':
            src,dst=args[1],args[2]
            if ':' in src:
                Path(dst).parent.mkdir(parents=True,exist_ok=True)
                Path(dst).write_bytes(remote_store[src])
            else:
                remote_store[dst]=Path(src).read_bytes()
            return subprocess.CompletedProcess(args,0,'','')
        if args[0]=='cat':
            return subprocess.CompletedProcess(args,0,remote_store[args[1]].decode(),'')
        return subprocess.CompletedProcess(args,0,'','')
    published=backup_module.publish(source,'vault:fx-prod',runner=remote_runner)
    assert published['status']=='OFFSITE_BACKUP_VERIFIED'
    restore_dir=tmp_path/'quarantine'
    restored=backup_module.restore('vault:fx-prod',source.name,restore_dir,runner=remote_runner)
    assert restored['status']=='OFFSITE_RESTORE_VERIFIED'
    backup_receipt=tmp_path/'backup.json'; restore_receipt=tmp_path/'restore.json'
    receipt_module.write('backup',source,backup_receipt)
    receipt_module.write('restore',restore_dir/source.name,restore_receipt)
    bundle_path=tmp_path/'dr-evidence.json'
    evidence_module.build(backup_receipt,restore_receipt,bundle_path)
    bundle=json.loads(bundle_path.read_text())
    final=gate_module.evaluate({'offsite_dr_evidence':bundle,'external_staging_passed':True,
                                'monitoring_alerts_configured':True,'owner_approval':True})
    assert final['status']=='READY_FOR_OWNER_REVIEW'
    assert final['deployment_allowed'] is False and final['execution_enabled'] is False
    assert final['orders_sent']==0

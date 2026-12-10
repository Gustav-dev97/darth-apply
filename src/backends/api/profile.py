"""
Profile endpoints.

Darth Apply is a single-user, local-first app, so there is exactly one
profile per installation. Endpoints for experiences, educations, skills,
links, projects, courses, languages and awards are sub-resources of
/api/profile.
"""

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session, selectinload

from db import (
    Award,
    Course,
    Education,
    Experience,
    Language,
    Link,
    Project,
    Skill,
    UserProfile,
    get_db,
)

from .schemas import (
    AwardCreate,
    AwardRead,
    CourseCreate,
    CourseRead,
    EducationCreate,
    EducationRead,
    ExperienceCreate,
    ExperienceRead,
    LanguageCreate,
    LanguageRead,
    LinkCreate,
    LinkRead,
    ProjectCreate,
    ProjectRead,
    SkillCreate,
    SkillRead,
    UserProfileRead,
    UserProfileUpdate,
)

router = APIRouter(prefix="/api/profile", tags=["profile"])

# ORM, schema de entrada e nome da lista em UserProfile, por tipo de item importado
_IMPORT_KINDS = {
    "experiences": (Experience, ExperienceCreate),
    "educations": (Education, EducationCreate),
    "skills": (Skill, SkillCreate),
    "links": (Link, LinkCreate),
    "projects": (Project, ProjectCreate),
    "courses": (Course, CourseCreate),
    "languages": (Language, LanguageCreate),
    "awards": (Award, AwardCreate),
}


def _require_profile(db: Session) -> UserProfile:
    """Fetch the singleton profile or fail with 409 if it doesn't exist yet."""
    profile = db.query(UserProfile).first()
    if not profile:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Profile must be created before adding sub-resources",
        )
    return profile


# --- Profile -----------------------------------------------------------------


@router.get("", response_model=UserProfileRead)
def get_profile(db: Session = Depends(get_db)):
    profile = (
        db.query(UserProfile)
        .options(
            selectinload(UserProfile.experiences),
            selectinload(UserProfile.educations),
            selectinload(UserProfile.skills),
            selectinload(UserProfile.links),
            selectinload(UserProfile.projects),
            selectinload(UserProfile.courses),
            selectinload(UserProfile.languages),
            selectinload(UserProfile.awards),
        )
        .first()
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not created yet")
    return profile


@router.put("", response_model=UserProfileRead)
def upsert_profile(payload: UserProfileUpdate, db: Session = Depends(get_db)):
    profile = db.query(UserProfile).first()
    if profile:
        for field, value in payload.dict().items():
            setattr(profile, field, value)
    else:
        profile = UserProfile(**payload.dict())
        db.add(profile)

    db.commit()
    db.refresh(profile)
    return profile


# --- Experience CRUD ---------------------------------------------------------


def _validate_experience_dates(start_date, end_date, is_current):
    if is_current:
        return None
    if end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="end_date must be greater than or equal to start_date",
        )
    return end_date


@router.post(
    "/experiences",
    response_model=ExperienceRead,
    status_code=status.HTTP_201_CREATED,
)
def create_experience(payload: ExperienceCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    data = payload.dict()
    data["end_date"] = _validate_experience_dates(
        data["start_date"], data["end_date"], data["is_current"]
    )
    exp = Experience(profile_id=profile.id, **data)
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return exp


@router.put("/experiences/{exp_id}", response_model=ExperienceRead)
def update_experience(
    exp_id: int, payload: ExperienceCreate, db: Session = Depends(get_db)
):
    exp = db.query(Experience).filter(Experience.id == exp_id).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Experience not found")
    data = payload.dict()
    data["end_date"] = _validate_experience_dates(
        data["start_date"], data["end_date"], data["is_current"]
    )
    for field, value in data.items():
        setattr(exp, field, value)
    db.commit()
    db.refresh(exp)
    return exp


@router.delete("/experiences/{exp_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_experience(exp_id: int, db: Session = Depends(get_db)):
    exp = db.query(Experience).filter(Experience.id == exp_id).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Experience not found")
    db.delete(exp)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Education CRUD ----------------------------------------------------------


def _validate_education_dates(start_date, end_date, is_current):
    if is_current:
        return None
    if end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="end_date must be greater than or equal to start_date",
        )
    return end_date


@router.post(
    "/educations",
    response_model=EducationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_education(payload: EducationCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    data = payload.dict()
    data["end_date"] = _validate_education_dates(
        data["start_date"], data["end_date"], data["is_current"]
    )
    edu = Education(profile_id=profile.id, **data)
    db.add(edu)
    db.commit()
    db.refresh(edu)
    return edu


@router.put("/educations/{edu_id}", response_model=EducationRead)
def update_education(
    edu_id: int, payload: EducationCreate, db: Session = Depends(get_db)
):
    edu = db.query(Education).filter(Education.id == edu_id).first()
    if not edu:
        raise HTTPException(status_code=404, detail="Education not found")
    data = payload.dict()
    data["end_date"] = _validate_education_dates(
        data["start_date"], data["end_date"], data["is_current"]
    )
    for field, value in data.items():
        setattr(edu, field, value)
    db.commit()
    db.refresh(edu)
    return edu


@router.delete("/educations/{edu_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_education(edu_id: int, db: Session = Depends(get_db)):
    edu = db.query(Education).filter(Education.id == edu_id).first()
    if not edu:
        raise HTTPException(status_code=404, detail="Education not found")
    db.delete(edu)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Skill CRUD --------------------------------------------------------------


@router.post("/skills", response_model=SkillRead, status_code=status.HTTP_201_CREATED)
def create_skill(payload: SkillCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    skill = Skill(profile_id=profile.id, **payload.dict())
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return skill


@router.put("/skills/{skill_id}", response_model=SkillRead)
def update_skill(skill_id: int, payload: SkillCreate, db: Session = Depends(get_db)):
    skill = db.query(Skill).filter(Skill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    for field, value in payload.dict().items():
        setattr(skill, field, value)
    db.commit()
    db.refresh(skill)
    return skill


@router.delete("/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_skill(skill_id: int, db: Session = Depends(get_db)):
    skill = db.query(Skill).filter(Skill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    db.delete(skill)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Link CRUD ---------------------------------------------------------------


@router.post("/links", response_model=LinkRead, status_code=status.HTTP_201_CREATED)
def create_link(payload: LinkCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    link = Link(profile_id=profile.id, **payload.dict())
    db.add(link)
    db.commit()
    db.refresh(link)
    return link


@router.delete("/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_link(link_id: int, db: Session = Depends(get_db)):
    link = db.query(Link).filter(Link.id == link_id).first()
    if not link:
        raise HTTPException(status_code=404, detail="Link not found")
    db.delete(link)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Project CRUD ------------------------------------------------------------


@router.post(
    "/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED
)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    project = Project(profile_id=profile.id, **payload.dict())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    db.delete(project)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Course CRUD -------------------------------------------------------------


@router.post("/courses", response_model=CourseRead, status_code=status.HTTP_201_CREATED)
def create_course(payload: CourseCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    course = Course(profile_id=profile.id, **payload.dict())
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: int, db: Session = Depends(get_db)):
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    db.delete(course)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Language CRUD -----------------------------------------------------------


@router.post(
    "/languages", response_model=LanguageRead, status_code=status.HTTP_201_CREATED
)
def create_language(payload: LanguageCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    lang = Language(profile_id=profile.id, **payload.dict())
    db.add(lang)
    db.commit()
    db.refresh(lang)
    return lang


@router.put("/languages/{lang_id}", response_model=LanguageRead)
def update_language(
    lang_id: int, payload: LanguageCreate, db: Session = Depends(get_db)
):
    lang = db.query(Language).filter(Language.id == lang_id).first()
    if not lang:
        raise HTTPException(status_code=404, detail="Language not found")
    for field, value in payload.dict().items():
        setattr(lang, field, value)
    db.commit()
    db.refresh(lang)
    return lang


@router.delete("/languages/{lang_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_language(lang_id: int, db: Session = Depends(get_db)):
    lang = db.query(Language).filter(Language.id == lang_id).first()
    if not lang:
        raise HTTPException(status_code=404, detail="Language not found")
    db.delete(lang)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Award CRUD --------------------------------------------------------------


@router.post("/awards", response_model=AwardRead, status_code=status.HTTP_201_CREATED)
def create_award(payload: AwardCreate, db: Session = Depends(get_db)):
    profile = _require_profile(db)
    award = Award(profile_id=profile.id, **payload.dict())
    db.add(award)
    db.commit()
    db.refresh(award)
    return award


@router.put("/awards/{award_id}", response_model=AwardRead)
def update_award(award_id: int, payload: AwardCreate, db: Session = Depends(get_db)):
    award = db.query(Award).filter(Award.id == award_id).first()
    if not award:
        raise HTTPException(status_code=404, detail="Award not found")
    for field, value in payload.dict().items():
        setattr(award, field, value)
    db.commit()
    db.refresh(award)
    return award


@router.delete("/awards/{award_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_award(award_id: int, db: Session = Depends(get_db)):
    award = db.query(Award).filter(Award.id == award_id).first()
    if not award:
        raise HTTPException(status_code=404, detail="Award not found")
    db.delete(award)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Importar currículo (PDF/DOCX) -------------------------------------------
#
# Fluxo em 3 passos (a leitura com IA demora, então roda em segundo plano):
#   1. POST /import-resume              -> {job_id}            (envia o arquivo)
#   2. GET  /import-resume/{job_id}     -> {status, progress, message, result}   (consulta até "done")
#   3. POST /import-resume/apply        -> grava o que o usuário confirmou (mesclar ou substituir)


def _convert_docx(path: Path):
    from resume_engine import convert_docx_to_pdf

    return convert_docx_to_pdf(path, path.parent)


@router.post("/import-resume")
def import_resume_start(file: UploadFile = File(...)):
    from resume_engine import resume_import

    from .llm_manager import get_llm

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".docx"):
        raise HTTPException(400, "Envie um arquivo PDF ou DOCX.")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"curriculo{suffix}"
        path.write_bytes(file.file.read())
        try:
            # o texto é lido aqui (rápido); só a IA roda em segundo plano
            job_id = resume_import.start_job(path, get_llm, _convert_docx)
        except ValueError as e:
            raise HTTPException(422, str(e))
    return {"job_id": job_id}


@router.get("/import-resume/{job_id}")
def import_resume_status(job_id: str):
    from resume_engine import resume_import

    job = resume_import.get_job(job_id)
    if not job:
        raise HTTPException(404, "Importação não encontrada (reinicie o envio do arquivo).")
    return job


def _profile_dict(profile) -> dict:
    """Perfil completo como dict (funciona com pydantic 1.x e 2.x)."""
    if hasattr(UserProfileRead, "model_validate"):
        return UserProfileRead.model_validate(profile, from_attributes=True).model_dump()
    return UserProfileRead.from_orm(profile).dict()


def _norm(value) -> str:
    from resume_engine.resume_import import _plain

    return _plain(str(value or ""))


def _dedupe_key(kind: str, d: dict) -> tuple:
    """Dois itens com a mesma chave são considerados o mesmo ao mesclar."""
    if kind == "experiences":
        return (_norm(d.get("company")), _norm(d.get("role")), str(d.get("start_date") or ""))
    if kind == "educations":
        return (_norm(d.get("institution")), _norm(d.get("degree")))
    if kind == "courses":
        return (_norm(d.get("name")), _norm(d.get("institution")))
    if kind == "links":
        return (_norm(d.get("url")).replace("https", "").replace("http", "").replace("www", ""),)
    if kind == "awards":
        return (_norm(d.get("title")),)
    return (_norm(d.get("name")),)


@router.post("/import-resume/apply")
def import_resume_apply(payload: dict, db: Session = Depends(get_db)):
    """
    Grava os dados confirmados pelo usuário.

    payload = {"mode": "merge" | "replace", "data": {"profile": {...}, "experiences": [...], ...}}
    - merge:   só acrescenta o que ainda não existe e preenche campos vazios do perfil.
    - replace: troca as listas importadas (só as que vieram com itens) e sobrescreve os campos do perfil enviados.
    Tudo ou nada: se algo falhar, nada é gravado.
    """
    mode = payload.get("mode", "merge")
    if mode not in ("merge", "replace"):
        raise HTTPException(400, "mode deve ser 'merge' ou 'replace'.")
    data = payload.get("data") or {}
    scalars = {k: (v.strip() if isinstance(v, str) else v) for k, v in (data.get("profile") or {}).items()}
    if scalars.get("state"):
        scalars["state"] = scalars["state"].upper()[:2]

    try:
        profile = db.query(UserProfile).first()
        if profile is None:
            try:
                base = UserProfileUpdate(**{k: v for k, v in scalars.items() if v not in (None, "")})
            except Exception:
                raise HTTPException(422, "Para criar o perfil preciso de nome completo e e-mail. Preencha os dois e tente de novo.")
            profile = UserProfile(**base.dict())
            db.add(profile)
            db.flush()
        else:
            for field in ("full_name", "email", "phone", "city", "state", "headline", "summary"):
                new = scalars.get(field)
                if not new:
                    continue
                if mode == "replace" or not getattr(profile, field):
                    setattr(profile, field, new)

        report: dict = {"added": {}, "skipped": {}, "invalid": []}
        for kind, (Model, Schema) in _IMPORT_KINDS.items():
            incoming = [i for i in (data.get(kind) or []) if isinstance(i, dict)]
            if not incoming:
                continue
            existing = list(getattr(profile, kind))
            if mode == "replace":
                for row in existing:
                    db.delete(row)
                existing = []
            seen = {_dedupe_key(kind, {c.name: getattr(r, c.name) for c in Model.__table__.columns}) for r in existing}
            added = skipped = 0
            for raw in incoming:
                item = {k: v for k, v in raw.items() if k != "invalid"}
                if raw.get("invalid"):
                    report["invalid"].append(f"{kind}: {raw.get('role') or raw.get('degree') or raw.get('name') or raw.get('title')} ({raw['invalid']})")
                    continue
                try:
                    clean = Schema(**item).dict()
                except Exception as e:
                    label = item.get("role") or item.get("degree") or item.get("name") or item.get("title") or kind
                    report["invalid"].append(f"{kind}: {label} (dados inválidos)")
                    continue
                if kind in ("experiences", "educations") and clean.get("is_current"):
                    clean["end_date"] = None
                key = _dedupe_key(kind, clean)
                if key in seen:
                    skipped += 1
                    continue
                seen.add(key)
                db.add(Model(profile_id=profile.id, **clean))
                added += 1
            report["added"][kind], report["skipped"][kind] = added, skipped
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(500, f"Não consegui salvar a importação: {e}")

    db.refresh(profile)
    return {"report": report, "profile": _profile_dict(get_profile(db))}

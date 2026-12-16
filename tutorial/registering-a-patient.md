# SJCARES Registry on DHIS2: registering and following a patient

A step-by-step guide for registry staff. There is also a 5-minute video of the same steps:
[SJCARES-DHIS2-Registering-a-Patient.mp4](SJCARES-DHIS2-Registering-a-Patient.mp4). It uses the **Capture** app in DHIS2. Screens are from
DHIS2 2.43; other versions look slightly different.

**Before you start** you need a DHIS2 login that is assigned to your hospital and can use the
SJCARES Childhood Cancer Registry program. On the local test server the login is `admin` /
`district` at http://localhost:8080.

## The registry workflow at a glance

| When | What you fill in | DHIS2 screen |
|---|---|---|
| Day 0 (first presented or admitted) | Essential information and demographics | Register the patient |
| Within 3 months | 02 Diagnosis | Diagnosis event |
| Within 3 months | 03 Staging | Staging event |
| When first treatment is known | 04 Treatment | Treatment event |
| Every 12 months after Day 0 | 05 Follow-Up | One new follow-up event per year |

DHIS2 schedules each form for you. Overdue forms show up in the working list.

---

## 1. Open Capture and choose the registry

1. Log in to DHIS2. The **Capture** app opens straight away (the registry sets it as the start
   page). If you land somewhere else, click the **apps menu** (the grid of squares, top right) and
   type **Capture**, or bookmark the Capture page.
2. At the top of the page check (Capture remembers your last choice):
   - **Program**: SJCARES Childhood Cancer Registry
   - **Organisation unit**: your hospital

You now see the **working list** of patients registered at your hospital. Click any row to open
that patient.

![Working list of registered patients](screens/00a_working_list.jpg)

## 2. Search first, so the patient is not registered twice

1. Click **Search** (top bar).
2. Search by **SJCARES ID**, **Medical Record Number**, or open **Search by attributes** to search
   by name and date of birth.
3. If the patient is found, open them instead of registering again.
   A child with a **second cancer** is enrolled again on the same person (see step 9).

![Search before registering](screens/00b_search.jpg)

## 3. Register the patient (Day 0)

1. Click **Create new sjcares patient**.
2. **Day 0** is the date the patient first presented or was admitted to your hospital.
3. The **SJCARES ID** is created automatically (`SJC-000001`, `SJC-000002`, ...). Do not change it.
4. Fill in the fields. Red asterisks (\*) are required.
   - If the patient has no national ID, tick **National ID not applicable**. The ID box disappears.
   - Phone and e-mail work the same way (**Not applicable** tick boxes).
   - If you answer **Yes** to knowing the caregiver's name, the caregiver name and education
     questions appear.
5. Click **Save sjcares patient**.

The small **(i)** next to a field shows its definition and the original REDCap variable name.

![Registration form](screens/01_register.jpg)

## 4. The patient dashboard

After saving you land on the patient's **enrollment dashboard**:

- **Left**: the four forms (Diagnosis, Staging, Treatment, Follow-Up), with any events already
  entered and their due dates.
- **Right**: the patient profile, enrollment details and notes.

To start a form, click **+ New ... event** under that form. To open a saved form, click its row.

![Enrollment dashboard](screens/02_patient_dashboard.jpg)

## 5. 02 Diagnosis (within 3 months)

1. Click **+ New 02 Diagnosis event**. **Date diagnosis form completed** is the date you fill it in.
2. Enter the onset and first-assessment dates, then **Does patient have a confirmed cancer
   diagnosis?**
   - **No**: enter the non-cancer diagnosis. The rest of the registry forms will warn you not to
     continue.
   - **Yes**: the diagnosis questions appear.
3. Choose **Topography / Site** and **Morphology** (ICD-O-3). Start typing to search the list,
   for example "9820" or "lymphoid".
4. **Age at Diagnosis** and the **ICCC-3 code** are filled in automatically (grey boxes). Check
   that the ICCC-3 code makes sense.
5. Complete HIV status, referral source and class of case.
6. Tick **Complete** and click **Save**. If something required is missing, DHIS2 lists it and
   will not save as complete.

Checks you may see: date of diagnosis before date of birth, a topography that does not match the
patient's gender, or dates out of order. Red messages must be fixed; yellow warnings ask you to
double-check.

![Diagnosis form with automatic age and ICCC-3 code](screens/03_diagnosis.jpg)

## 6. 03 Staging (within 3 months)

Staging shows **only the questions for this patient's cancer type**, based on the ICCC-3 code from
the Diagnosis form. A child with leukaemia sees the CNS and white cell count questions; a child
with Wilms tumour sees the renal staging questions; and so on.

1. Click **+ New 03 Staging event**.
2. Answer **Toronto Tier 1**, then the **Tier 2** question that appears.
3. Long staging definitions are in the **(i)** next to the field.
4. Tick **Complete** and **Save**.

If the ICCC-3 code is one with no staging (for example chronic myeloproliferative diseases), a
message says staging is not applicable.

![Staging form for a leukaemia patient](screens/04_staging.jpg)

## 7. 04 Treatment

1. Click **+ New 04 Treatment event**.
2. Enter the referral date and whether curative treatment was given **entirely at your site**.
   - **Yes**: start date, protocol, and the treatment check lists appear (chemotherapy agents,
     radiation sites, surgery, transplant, retinoblastoma-specific, palliative care).
   - **No**: choose the reason. If the patient was treated at another centre, the centre's name
     and address appear.
3. Tick **Complete** and **Save**.

## 8. 05 Follow-Up (every year)

Add **one follow-up event per year** (Year 1 at 12 months after Day 0, then yearly).

1. Click **+ New 05 Follow-Up (annual) event**. **Date of Follow Up** is the follow-up date.
2. **Disease status**: in Year 1 you are asked whether the patient achieved remission. From Year 2
   on, if the previous follow-up ended in remission you are asked **"Is the patient STILL in
   remission?"** instead. **Remission status at end of this follow-up** fills in automatically.
3. Record treatment since the last follow-up (including **treatment abandonment**).
4. **Last Known Vital Status**:
   - **Alive**: date of last follow-up and source.
   - **Dead**: date, cause(s) and place of death appear.
5. Update contact details if they have changed.
6. Tick **Complete** and **Save**.

![Follow-up form](screens/05_followup.jpg)

## 9. Common situations

| Situation | What to do |
|---|---|
| Patient already registered | Search (step 2) and open the existing record. Never create a second person. |
| Second cancer in a registered child | A patient can have only one *active* enrollment at a time. Complete the first enrollment (enrollment widget on the right → **Complete**), then enroll the same person again. Agree locally how follow-up of the first cancer continues. |
| Not a cancer diagnosis | Answer **No** to confirmed cancer on the Diagnosis form and stop there. |
| A value was entered wrongly | Open the event, click **Edit event**, correct it and **Save**. |
| You must stop partway | Save without ticking **Complete**. The form stays open for later. |
| Internet drops | Wait until the top bar shows **Online** again, then reopen the form and check your entries were saved before closing the browser. |

## 10. See your hospital's numbers

Open the **Dashboard** app and choose **SJCARES Registry overview**: patients registered, confirmed
cancers, deaths and abandonment, cases by ICCC-3 group, registrations by year, vital status, and a
summary table. The numbers refresh after the analytics tables are updated (nightly on a
production server; on the test server use **Data Administration → Analytics Tables → Start
export**).

![Registry dashboard](screens/06_registry_dashboard.jpg)

---

**Protect patient data.** Names, national ID, medical record number, address, phone and e-mail are
identifiers. Do not put identifiable information in comment boxes, do not share logins, and log
out on shared computers.

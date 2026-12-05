CREATE view  [dbo].[EMR_BLOOD_APPLY_REPORT]
as
select 
	a.AppId AS ID,
	a.ApplyNo  AS APPLY_NUMBER,
	ORG_CODE='49557032X', 
	ORG_NAME='山东省第二人民医院',
	a.PatName  AS PAT_NAME,
	CASE WHEN PATINDEX('%男%',a.Sex ) >0 THEN 1
		 WHEN PATINDEX('%女%',a.Sex ) >0 THEN 2
		 ELSE null  END as PAT_SEX,
	a.Age      AS PAT_AGE,
	PAT_AGE_M = 'NULL',
	a.Weight   AS PAT_WEIGHT,
	PAT_TYPE_CODE='2',
	a.HospNo             AS VISITING_NUM,
	a.DeptCode             AS DEPT_ID,
	a.DeptName           AS DEPT_NAME,
	ApplyDocName         AS APPLY_DOC_NAME,
	APPLY_DOC_ID='NULL',
	a.CreateDate AS CREATE_TIME,
	b.UserTrueName       AS VERIFY_DOC_NAME,
	VERIFY_DOC_ID='NULL',
	CASE a.Status
		 WHEN '0' THEN '1'
		 WHEN '1' THEN '2'
		 WHEN '2' THEN '3'
		 WHEN '-1' THEN '9'
		ELSE NULL END	 AS  APPLY_STATUS,
	a.HigVerifyTime      AS  VERIFY_TIME,
	CASE a.ApplyType
		 WHEN '1' THEN '紧急'
		 WHEN '2' THEN '常规'
		 WHEN '3' THEN '常规'
	     ELSE '常规' END         AS  TRANSFUSION_PROPERTIES,
		 case when a.ApplyType=1 THEN '2' when a.ApplyType=2 THEN '1'when a.ApplyType=3 THEN '3'else '1'end as TRANSFUSE_CODE,
	a.TransTarget    AS  TRANSFUSE_NAME,
			CASE a.UseBloodHistory WHEN '0' THEN '0'
		                           WHEN '无' THEN '0'
            ELSE '1' END AS  TRANSFUSION_HISTORY,

	DIAGNOSE_CODE='NULL',
	a.DiagValue         AS  DIAGNOSE_NAME,
	FLAG_OPERATION='NULL',
	REGISTER_DOC_ID='NULL',
	a.ApplyDocName REGISTER_DOC,
CASE
           WHEN ABOType = 'A型' THEN '1'
           WHEN ABOType = 'B型' THEN '2'
           WHEN ABOType = 'O型' THEN '3'
           WHEN ABOType = 'AB型' THEN '4'
           ELSE '5'
       END AS BLOOD_TYPE, -- ABO血型代码：1A型 2B型 3O型 4AB型 5不详 6未查

       CASE
           WHEN RhDType='阴性' THEN '1'--YIN
           WHEN RhDType='阳性' THEN '2'--YANG
           ELSE '4'
       END AS BLOOD_RH, -- RH血型代码：1Rh阴性 2Rh阳性 3不详 4未查
	a.IrregularAnti	   AS IRREGULAR_ANTIBODY,
	ALT,
	HBsAg	HBSAG,
    HCV,
	HIV,
	TPAb	SYPHILIS,
	HGB		HB,
    HCT,
	RBC,
	WBC,
	PLT PLATELET,
	FIB,
	PT,
	APTT,
	'370104' DISTRICT_CODE ,
	a.ApplySheetSendTime			AS		SYSTEM_TIME	
	from Doc_ApplySheet a 
	left  join (SELECT AppId,  HGB,RBC,HCT,PLT,TT,APTT,INR,PT,FIB,WBC,ALT,AST,HBsAg,HBeAg,HBeAb,HBsAb,HBcAb,HIV,HCV,TPAb
FROM (
SELECT   ItemCode,Result,AppId FROM dbo.Lis_ResultRef where  Type='申请单'  )
 AS c PIVOT( MAX(Result) FOR ItemCode IN (HGB,RBC,HCT,PLT,TT,APTT,INR,PT,FIB,WBC,ALT,AST,HBsAg,HBeAg,HBeAb,HBsAb,HBcAb,HIV,HCV,TPAb)) T )T on a.AppId=T.AppId
	left join Sys_User b on a.HigDocCode=b.UserName
	where isnull(a.IsDeleted,0) =0 and a.Status !=1

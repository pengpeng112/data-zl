CREATE view [dbo].[v_ewell_blood]
as
select 
bg.BloodPocketNo PACK_NO, --血袋号
bg.ComponentCode BAR_CODE,--条码号
'' as ORDER_NO,--医嘱号
bb.Name BLOOD_NAME,--血液名称
bg.BloodAmount DOSAGE,--血量
bg.Unit UNIT,--血量单位
REPLACE(bg.ABOType,'型','') PACK_BLOOD_TYPE,--血袋中血液的血型
app.VisitNo PATIENT_ID,--同病人视图的patient_id
y.CardNo MRN,--同病人视图的mrn  ！！！！！！！！！！！！！
app.PatNum SERIES,--同病人视图的series(住院次数)
app.PatName PATIENT_NAME,--病人姓名
app.Sex SEX,--性别
app.Age AGE,--年龄
app.BedNo BED_NO,--床号
app.WardCode WARD_CODE,--病区代码
app.WardName WARD_NAME,--病区代码
bg.SendTime GRANT_TIME,--发血时间
bg.CollectTime MAKE_TIME,--制备日期
bg.ExpireTime EFFECTIVE_TIME,--有效期
app.UseBloodTime PLAN_TIME,--执行时间
app.DiagValue SUIT_SYMPTOM,--适用病症
replace(app.ABOType,'型','') PATIENT_BLOOD_TYPE,--病人血型
case when app.RhDType='阳性' then '+'
     when app.RhDType='阴性' then '-'else app.RhDType end as RH_TYPE--RH血型
from Doc_ApplySheet app
join Xk_BloodBag bg on app.AppId=bg.AppId
join Yy_MedRecords y on app.VisitNo=y.VisitNo
join Dict_BloodBreed bb on bg.BloodBreedId=bb.Id
where bg.IsSended=1

CREATE view  [dbo].[EMR_BLOOD_APPLY_REPORT_ITEM]
as
select 
		a.Id as ID,
		b.ApplyNo				as APPLY_NUMBER,
		ORG_CODE='49557032X',
		ORG_NAME='山东省第二人民医院', 
		case a.BloodBreedId		
		when '2'	then '12'
		when '3'	then '14'
		when '4'	then '14'
		when '5'	then '12'
		when '9'	then '44'
		when '13'	then '32'
		when '14'	then '32'
		when '16'	then '5'
		when  '103' then '9'
		when  '104' then '9'
		when  '105' then '9'
		when  '106' then '9'
		when  '107' then '9'
		when  '108' then '16'
		when  '109' then '42'
			when  '114' then '33'
				when  '115' then '33'
					when  '117' then '2'
		end
			as BLOOD_KIND,
		a.Amount				as BLOOD_VOLUME,
		case a.Unit
		when '治疗量' then '1'
		when 'U'      then '2'
		when 'ML'     then '3'
		when 'ml'     then '3'
		when 'L'      then '4'
		else null end
		as BLOOD_UNIT_CODE,
		a.Unit					as BLOOD_UNIT_NAME,
		 b.TransTarget 
		as TRANSFUSE_PURPOSE,
		'370104' DISTRICT_CODE,
		b.CreateDate as SYSTEM_TIME,
b.HospNo VISITING_NUM,
b.PatName NAME,
CASE WHEN PATINDEX('%男%',b.Sex ) >0 THEN 1
		 WHEN PATINDEX('%女%',b.Sex ) >0 THEN 2
		 ELSE null  END as SEX_CODE,
b.IDNum ID_NUM
from Doc_ApplyItems a inner join Doc_ApplySheet b on a.AppId=b.AppId
where isnull(b.IsDeleted,0) =0 and b.Status !=1

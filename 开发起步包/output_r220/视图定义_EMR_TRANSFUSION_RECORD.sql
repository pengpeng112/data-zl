CREATE view  [dbo].[EMR_TRANSFUSION_RECORD]
as
	select  distinct
	a.BgId AS ID,
	'CK' +CONVERT(VARCHAR(20),  300000+a.BgId) AS IN_CREDIT_ID ,
	'49557032X' as ORG_CODE,
	'山东省第二人民医院'as ORG_NAME,
	'2' as PAT_TYPE_CODE,--患者类别
	d.VisitNo as VISITING_NUM,--病人就诊号
	a.BloodPocketNo as BAGS_NO,--血袋编码
	d.ApplyNo as APPLY_NUM,--输血申请单编号
	d.DeptName as DEPT_NAME, --科室名称
	o.DepartmentCode as DEPT_CODE, --科室编码
	
	d.WardName as WARD_NAME, --病区名称
	'' as EORD_NUM,--病房号
	d.BedNo as SICKBED_NUM, --病床号
	d.PatName as NAME,--患者姓名
	CASE d.Sex
		 WHEN '男' THEN '1'
		 WHEN '女' THEN '2'
		 ELSE NULL END 
	as SEX_CODE,--性别代码
	
	d.Sex as SEX_NAME,--性别名称
	isnull(d.IDNum,'-') as ID_NUM, --身份证号
	CASE d.ABOType 
		 WHEN 'AB型' THEN '4'
		 WHEN 'O型' THEN '3'
		 WHEN 'B型' THEN '2'
		 WHEN 'A型' THEN '1'
		 ELSE NULL END 
	as ABO_CODE,--ABO血型代码
	d.ABOType as ABO_NAME,--ABO血型名称
	CASE d.RhDType
		 WHEN '阴性' THEN '1'
		 WHEN '阳性' THEN '2'
		 ELSE NULL END 
	 as RH_CODE,--Rh血型代码,
	  d.RhDType as RH_NAME,--Rh血型名称,
	   CASE 
          WHEN d.UseBloodHistory = '0' THEN '1' 
		  WHEN d.UseBloodHistory is NULL THEN '1'
		  WHEN d.UseBloodHistory = '无' THEN '1'
		  ELSE '2' END AS TRANSFUSION_CODE,--输血史标志代码
	CASE 
		 WHEN d.ApplyType='1' THEN '3'
		 WHEN d.ApplyType in('2','4','5') THEN '2'
		 WHEN d.ApplyType='3' THEN '1' END   AS TRANSFUSION_NATURE,--输血性质代码
	case  
	     WHEN d.ApplyType ='1' THEN '紧急'
		 WHEN d.ApplyType in('2','4','5') THEN '常规'
		 WHEN d.ApplyType ='3' THEN '备血' END  as TRANSFUSION_NATURE_NAME,--输血性质名称
	CASE d.ApplyABO 
		 WHEN 'AB型' THEN '4'
		 WHEN 'O型' THEN '3'
		 WHEN 'B型' THEN '2'
		 WHEN 'A型' THEN '1'
		 ELSE NULL END as APPLY_ABO_CODE,--申请ABO血型代码
	d.ApplyABO as APPLY_ABO_NAME,--申请ABO血型名称

	CASE d.ApplyRHD 
	WHEN '阳性' THEN '2'
	WHEN '阴性' THEN '1'
	ELSE '4' END
	as APPLY_RH_CODE,--申请Rh血型代码

	CASE d.ApplyRHD 
	WHEN '阳性' THEN 'Rh阳性'
	WHEN '阴性' THEN 'Rh阴性'
	ELSE '未查' END
	as APPLY_RH_NAME,--申请Rh血型名称
	case e.Id		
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
			as  TRANSFUSION_VAR_NAME,--输血品种名称

	a.BloodAmount * e.ScaleFactor
	 as BLOOD_ML,--输血量

	a.BloodAmount BLOOD_AMOUNT,
	a.Unit as BLOOD_UNDIT,--输血量计量单位
	f.ConfigVerifyResult as  P_BLOOD,--交叉配血结果
	a.StartInfuTime as START_TIME,--输血开始时间
	a.EndInfuTime as END_TIME,--输血结束时间
	'' as BEFOR_TEMPER,--输血前体温
	'' as BEFOR_HEART,--输血前心率
	'' as BEFOR_BREATH,--输血前呼吸频率,
	'' as BEFOR_PRESS,--输血前血压,
	'' as OPER_F,--输血前指标检测人员,
	'' as END_TEMPER,--输血后体温,
	'' as END_HEART,--输血后心率,
	'' as END_BREATH,--输血后呼吸频率,
	'' as END_PRESS,--输血后血压,
	'' as END_F,--输血后指标检测人员,
	T.HGB as BEFORE_HGB,--输血前血红蛋白,
	T.HCT as BEFORE_HCT,--输血前红细胞比容,
	T.RBC as BEFORE_RBC,--输血前红细胞,
	T.WBC as BEFORE_WBC,--输血前白细胞,
	T.PLT as BEFORE_PLT,--输血前血小板,
	T.PT as BRFORE_PT,--输血前凝血酶原时间,
	T.APTT as BEFORE_APTT,--输血前活化部分凝血活酶时间
	--T.TP as BEFORE_FIB,--输血前纤维蛋白原,
	--T.HGB1 as AFTER_HGB,--输血后血红蛋白
	--T.HCT1 as AFTER_HCT,--输血后红细胞比容
	--T.RBC1 as AFTER_RBC,--输血后红细胞
	--T.WBC1 as AFTER_WBC,--输血后白细胞
	--T.PLT1 as AFTER_PLT,--输血后血小板
	--T.TT1 as AFTER_PT,--输血后凝血酶原时间
	--T.APTT1 as AFTER_APTT,--输血后活化部分凝血活酶时间
	--T.TP1 as AFTER_FIB,--输血后纤维蛋白原
	CASE i.IsBelong
	WHEN '是' THEN '1'
	ELSE '0' END
	as BT_REACTION_MARK,--输血反应标志
	CASE i.ReactionTypeCode 
	WHEN 'NULL' THEN 'NULL'
	ELSE '9' END
	as BT_REACTION_TYPE_CODE,--输血反应类型代码
	i.ReactionType as BT_REACTION_TYPE_NAME,--输血反应类型名称
	i.Symptom as BAD_REACTION,--不良反应描述
	i.DocDisposalMethod as DEAL_WAY,--处置方法
	d.TransTarget as TRANSFUSION_REASON,--输血原因
	'370104' as DISTRICT_CODE,--行政区划
	'INSERT'as EXCHANGE_TYPE,--交换类型
	SendTime as SYSTEM_TIME --数据上传时间
	from Doc_ApplySheet d 
	left join Sys_Department o on d.DeptCode=o.DepartmentCode
	inner join Xk_BloodBag a on d.AppId=a.AppId
	left join Dict_BloodBreed e on a.BloodBreedId = e.Id
	left join Lis_CrossConfig f on a.BgId=f.BgId and d.AppId=f.AppId
	--left join Xk_AssessAfterTransfusion h on h.ApplySheetId = d.SerialNo
	left join Xk_UnusualReaction i on i.AppId = d.AppId and i.IsBelong='是'
	left  join (SELECT AppId,  HGB,RBC,HCT,PLT,TT,APTT,INR,PT,FIB,WBC,ALT,AST,HBsAg,HBeAg,HBeAb,HBsAb,HBcAb,HIV,HCV,TPAb
FROM (
SELECT   ItemCode,Result,AppId FROM dbo.Lis_ResultRef where  Type='申请单'  )
 AS c PIVOT( MAX(Result) FOR ItemCode IN (HGB,RBC,HCT,PLT,TT,APTT,INR,PT,FIB,WBC,ALT,AST,HBsAg,HBeAg,HBeAb,HBsAb,HBcAb,HIV,HCV,TPAb)) T )T on a.AppId=T.AppId
	where a.IsSended=1
